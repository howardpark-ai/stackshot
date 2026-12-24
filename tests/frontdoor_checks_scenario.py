"""The front door's member read, its sign-in boards and its token verify.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite frontdoor_checks  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_frontdoor_members():
    """Scenario test for the members file's records: a member may be a list of backends (the older form) or an object with `boards`, `aliases` and `emails`, so a person who signs in with
several addresses, or is stored under a name, is one member of a board behind the front door (`core/frontdoor_files.py`, `core/behind_door_members.py: people`, `core/members.py`, `web/auth/oauth.py: _who`).

Offline and hermetic, one process: made-up config tables and members files in a scratch folder, no board server, no port.

Covers:
  * `read_member_records`: the list form and the object form; the key of a list is the member's one address as written; the object's `emails` are lower-cased and
    deduplicated and replace the key as the address; an object with no `emails` and an address for a key keeps the key; `aliases` are trimmed, deduplicated and empty ones dropped; a value of any other
    shape is a member of nothing; a `boards` that is no list is no boards; a key that is empty is left out; the older reader `read_members` answers what it always did for the list form and reads the
    object's `boards`; a file that is not JSON or not an object is a FileError;
  * `member_of_address`: found by any listed address in any case; the first member when two list one; "" for an address nobody has, an empty one and a name;
  * no name or address belongs to two members: keys first, then the file's order; what is dropped is told; an `emails` entry with no `@` is not read; the older list form is read as before;
  * names are compared as the board looks them up (white space collapsed, casefolded: two spaces or a sharp s do not make a second name), anything with an `@` by case and surrounding spaces only;
  * a member on no board takes no alias or address from a member who is on one, by its key or by its lists; a blank alias or address, or one that is no text, is told like the other drops;
  * a key with a character outside printable ASCII is noted (the front door's headers cannot carry it) and read like any other, and the board logs it;
  * the board's log says each thing dropped from the file, once;
  * `behind_door_members.people` and `members`: the members of one board in the file's order, with their aliases and addresses; two keys that differ only in case are one member (the first); None for a board that
    does not read its members from a front door; () for a file that cannot be read;
  * `members.build`: a person named by the key with the aliases and addresses the file gives, `person_of_email` finds each address (and not another), `person_of` finds the name and an alias, the older
    address-keyed form builds the person it always built;
  * `oauth._who` on a board behind a door: the signed identity is matched to a member by the key alone, exactly (never an alias, another address or another case): the answer is one of the person's addresses, or the
    signed name for a person with none, and the signed address itself when it is one of the person's addresses, the second included; an alias or address of one member never takes another's call; the
    placeholder is nobody; a request with no identity is refused;
  * naming where the members file is not there at all (`members.naming`): `names`, `person_of`, `opener_person` and the step parsers read the configured `[instance] owner` and `owner_aliases`, while the
    members, the sign-in addresses and `oauth._who` stay nobody; a file that is there and cannot be used (not valid, empty, unreadable, a folder, a link to nothing, a path that cannot be looked at)
    names nobody, as does a table whose members_file or board_name cannot be used; the answer follows the file as it comes and goes.

    tests/run-suite frontdoor_checks       -> exit 0 / 1"""
    import contextlib, io, json, os, sys, tomllib
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch

    from stackshot.core import behind_door as door, behind_door_log as dlog, behind_door_members as dmem, behind_door_settings as dset, frontdoor_files as files, members as mem

    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


    T = _scratch.mkdtemp(prefix="doormembers-")
    n_files = [0]


    def write(obj):
        n_files[0] += 1
        p = os.path.join(T, f"members{n_files[0]}.json")
        with open(p, "w") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj))
        return p


    M = files.Member
    FILE = {
        "alice@example.test": ["main", "barn"],
        "bob": ["barn"],
        "Pat": {"boards": ["main"], "aliases": ["PJ", " PJ ", "", "H"], "emails": ["Pat@Example.Test", "pat@example.test", "pat2@example.test"]},
        "dave@example.test": {"boards": ["main", 5, " "], "aliases": "no"},
        "eve@example.test": "main",
        "frank@example.test": {"boards": "main"},
        "": ["main"],
    }
    p = write(FILE)
    recs = files.read_member_records(p)
    check("records: an address key with a list is that one address", recs["alice@example.test"] == M(("main", "barn"), (), ("alice@example.test",)), recs.get("alice@example.test"))
    check("records: a key with a list is the address as written, whether or not it looks like one (the older form reads as before)", recs["bob"] == M(("barn",), (), ("bob",)), recs.get("bob"))
    check("records: an object gives its boards, its aliases (trimmed, deduplicated, no empty one) and its addresses (lower case, deduplicated), replacing the key as the address",
          recs["Pat"] == M(("main",), ("PJ", "H"), ("pat@example.test", "pat2@example.test")), recs.get("Pat"))
    check("records: an object with an address key and no emails keeps the key as its address; a boards list drops what is no name; aliases that are no list are none",
          recs["dave@example.test"] == M(("main",), (), ("dave@example.test",)), recs.get("dave@example.test"))
    check("records: a value that is neither a list nor an object is a member of nothing; so is a boards that is no list", recs["eve@example.test"].boards == () and recs["frank@example.test"].boards == (), recs)
    check("records: an empty key is left out", "" not in recs and list(recs) == ["alice@example.test", "bob", "Pat", "dave@example.test", "eve@example.test", "frank@example.test"], list(recs))
    check("records: the older reader answers the list form as it did and reads an object's boards",
          files.read_members(p) == {"alice@example.test": ["main", "barn"], "bob": ["barn"], "Pat": ["main"], "dave@example.test": ["main"], "eve@example.test": [], "frank@example.test": []}, files.read_members(p))
    for label, text in (("not JSON", "{nope"), ("a list", "[1]"), ("a string", '"x"')):
        try:
            files.read_member_records(write(text)); ok = False
        except files.FileError:
            ok = True
        check(f"records: a file that is {label} is a FileError", ok)

    # ---- member_of_address
    check("address: any listed address finds the member, in any case", files.member_of_address(recs, "PAT2@example.test") == "Pat" and files.member_of_address(recs, " pat@example.test ") == "Pat")
    check("address: an address key finds itself", files.member_of_address(recs, "Alice@Example.Test") == "alice@example.test")
    check("address: nobody's address, an empty one, a name and an address that was replaced by emails are no member",
          files.member_of_address(recs, "nobody@example.test") == "" and files.member_of_address(recs, "") == "" and files.member_of_address(recs, "bob") == "" and files.member_of_address(recs, "Pat") == "")
    twice = {"a@x.test": M(("main",), (), ("shared@x.test",)), "b@x.test": M(("main",), (), ("shared@x.test",))}
    check("address: two members that list one address, the first in the file's order is it", files.member_of_address(twice, "shared@x.test") == "a@x.test")

    # ---- no name or address belongs to two members
    NOT_ASCII = "is not printable ASCII"
    def cfgd_of(path):
        return tomllib.loads(f'[behind_frontdoor]\nmembers_file = "{path}"\nboard_name = "main"\n')
    def read(obj):
        said = []
        return files.read_member_records(write(obj), said), said
    def dropped(said):
        """The notes about what was dropped: all but the warning about a key the front door cannot carry (checked on its own below)."""
        return [n for n in said if NOT_ASCII not in n]
    r, said = read({"alice": {"boards": ["main"], "aliases": ["Bob", "AL"], "emails": ["a@x.test"]}, "bob": {"boards": ["main"], "emails": ["b@x.test"]}})
    check("unique: an alias that is another member's key (in any case) is dropped and told", r["alice"].aliases == ("AL",) and r["bob"].emails == ("b@x.test",) and any("alias" in n and "'bob'" in n for n in said), (r, said))
    r, said = read({"ann": {"boards": ["main"], "emails": ["bo@x.test", "ann@x.test"]}, "bo@x.test": ["main"]})
    check("unique: an address that is another member's key is dropped from the first, even though the key comes later", r["ann"].emails == ("ann@x.test",) and r["bo@x.test"].emails == ("bo@x.test",) and files.member_of_address(r, "bo@x.test") == "bo@x.test" and len(said) == 1, (r, said))
    r, said = read({"ann": {"boards": ["main"], "emails": ["bo", "ann@x.test"]}, "bo": ["main"]})
    check("unique: an entry of emails with no @ is not read, and told", r["ann"].emails == ("ann@x.test",) and any("no @" in n for n in said), (r, said))
    r, said = read({"ann": {"boards": ["barn"], "aliases": ["Boss"], "emails": ["shared@x.test"]}, "cat": {"boards": ["main"], "aliases": ["boss", "kitty"], "emails": ["Shared@x.test", "cat@x.test"]}})
    check("unique: an alias and an address an earlier member has (on any board) are dropped from the later one, in any case", r["cat"].aliases == ("kitty",) and r["cat"].emails == ("cat@x.test",) and r["ann"].emails == ("shared@x.test",) and len(said) == 2, (r, said))
    r, said = read({"Pat": {"boards": ["main"], "emails": ["p1@x.test"]}, "pat": {"boards": ["main"], "emails": ["p2@x.test"]}})
    check("unique: of two keys that differ only in case only the first is a member, so the second's address finds nobody", list(r) == ["Pat"] and files.member_of_address(r, "p2@x.test") == "" and len(said) == 1, (r, said))
    r, said = read({"zed@x.test": {"boards": ["main"], "emails": ["other@x.test"]}})
    check("unique: an object with emails and an address for a key is only the listed addresses", r["zed@x.test"].emails == ("other@x.test",) and files.member_of_address(r, "zed@x.test") == "", r)
    r, said = read({"Alice@X.test": ["main"]})
    check("older form: a mixed-case address key keeps the address as written, and a sign-in service finds it in any case", r["Alice@X.test"].emails == ("Alice@X.test",) and files.member_of_address(r, "alice@x.test") == "Alice@X.test" and said == [], (r, said))
    check("unique: the older reader still lists every key as the file has it", files.read_members(write({"Pat": ["a"], "pat": ["b"]})) == {"Pat": ["a"], "pat": ["b"]})

    # ---- names are compared as the board looks them up; anything with an @ by case and surrounding spaces only
    SHARP, SS = "Stra" + chr(223) + "e", "STRASSE"
    for label, alias, key in (("two spaces", "Bob  Lee", "Bob Lee"), ("a tab and another case", "bob\tLEE", "Bob Lee"), ("a sharp s spelled ss", SS, SHARP), ("two spaces in the key", "Bob Lee", "Bob  Lee")):
        r, said = read({"ann": {"boards": ["main"], "aliases": [alias, "Annie"], "emails": ["a@x.test"]}, key: {"boards": ["main"], "emails": ["b@x.test"]}})
        check(f"fold: an alias that is another member's key but for {label} is dropped and told", r["ann"].aliases == ("Annie",) and len(dropped(said)) == 1 and "an alias of 'ann'" in dropped(said)[0], (r, said))
    r, said = read({"ann": {"boards": ["main"], "aliases": ["Jo Ann"]}, "cat": {"boards": ["main"], "aliases": ["jo   ann", "kitty"]}})
    check("fold: an alias an earlier member has but for its spacing is dropped from the later one", r["ann"].aliases == ("Jo Ann",) and r["cat"].aliases == ("kitty",) and len(said) == 1, (r, said))
    for label, first, second in (("repeated spaces and case", "Bob Lee", "bob  lee"), ("a sharp s spelled ss", SHARP, SS), ("surrounding spaces", "Bob Lee", " Bob Lee "),
                                 ("surrounding spaces and case on an address", "a@x.test", " A@X.test ")):
        r, said = read({first: ["main"], second: ["barn"]})
        check(f"fold: two keys that differ only in {label} are one member, the first, with its boards alone", list(r) == [first] and r[first].boards == ("main",) and len(dropped(said)) == 1 and "only the first is a member" in dropped(said)[0], (r, said))
    street = "stra" + chr(223) + "e@x.test"
    r, said = read({street: ["main"], "strasse@x.test": ["main"]})
    check("fold: two address keys that only casefold would join are two members", list(r) == [street, "strasse@x.test"] and dropped(said) == [], (r, said))
    r, said = read({"ann": {"boards": ["main"], "aliases": [street], "emails": [street]}, "bo": {"boards": ["main"], "aliases": ["strasse@x.test"], "emails": ["strasse@x.test"]}})
    check("fold: two addresses that only casefold would join stay each member's own, as aliases too", r["ann"].emails == (street,) and r["bo"].emails == ("strasse@x.test",) and r["bo"].aliases == ("strasse@x.test",) and said == [], (r, said))

    # ---- a member on no board takes nothing from a member who is on one
    r, said = read({"gone": {"boards": [], "aliases": ["Boss", "old"], "emails": ["shared@x.test", "gone@x.test"]}, "ann": {"boards": ["main"], "aliases": ["boss"], "emails": ["Shared@x.test"]}})
    check("no board: an earlier entry on no board takes no alias or address from a member who is on one, and is told",
          r["ann"] == M(("main",), ("boss",), ("shared@x.test",)) and r["gone"] == M((), ("old",), ("gone@x.test",)) and len(said) == 2 and all("of 'gone' is already 'ann'" in n for n in said), (r, said))
    check("no board: the file's order is kept, and the address finds the member who is on a board, its own address the other",
          list(r) == ["gone", "ann"] and files.member_of_address(r, "shared@x.test") == "ann" and files.member_of_address(r, "gone@x.test") == "gone", r)
    r, said = read({"shared@x.test": [], "Boss": "main", "ann": {"boards": ["main"], "aliases": ["boss"], "emails": ["shared@x.test"]}})
    check("no board: nor by its key (an empty list's address, a name of a value that is no list)",
          r["ann"] == M(("main",), ("boss",), ("shared@x.test",)) and r["shared@x.test"].emails == () and r["Boss"].emails == () and files.member_of_address(r, "shared@x.test") == "ann" and len(said) == 2, (r, said))
    r, said = read({"gone": {"aliases": ["ann"], "emails": ["bo@x.test"]}, "ann": ["main"], "bo@x.test": ["main"]})
    check("no board: a key of a member who is on a board stays that member's, as ever", r["gone"] == M((), (), ()) and r["ann"].boards == ("main",) and r["bo@x.test"].emails == ("bo@x.test",) and len(said) == 2, (r, said))
    r, said = read({"g1": {"aliases": ["g2", "spare"], "emails": ["s@x.test"]}, "g2": {"emails": ["s@x.test"]}})
    check("no board: among the entries on no board the rule is the old one: keys first, then the file's order", r["g1"] == M((), ("spare",), ("s@x.test",)) and r["g2"] == M((), (), ()) and len(said) == 2, (r, said))
    r, said = read({"pat": [], "Pat": ["main"]})
    check("no board: of two keys that are one name the first is the member, also when it is the one on no board", list(r) == ["pat"] and r["pat"].boards == () and len(said) == 1, (r, said))

    # ---- a key the front door's headers cannot carry is warned about, and read as before
    E, GREEK, NBSP = chr(0xE9), chr(0x391) + chr(0x3BD) + chr(0x3BD) + chr(0x3B1), chr(0xA0)
    for label, key in (("an accented letter", "Ren" + E), ("a script outside ASCII", GREEK), ("an address", "ren" + E + "@x.test"), ("a no-break space inside", "Bo" + NBSP + "Lee"),
                       ("a tab inside", "Bo\tLee"), ("a delete character", "Bo" + chr(127) + "b")):
        r, said = read({key: {"boards": ["main"], "aliases": ["Other " + label], "emails": ["k@x.test"]}, "plain": ["main"]})
        named = "the address-keyed entry 1" if "@" in key else repr(key)      # a key that is an address is named by its place: the line goes to the log
        check(f"ascii: a key with {label} is warned about once, naming the way out", len(said) == 1 and NOT_ASCII in said[0] and named in said[0] and ("@" not in key or key not in said[0]) and "use an ASCII key and put the other spelling in aliases" in said[0], said)
        check(f"ascii: ...and the entry with {label} is read as before, never dropped", list(r) == [key, "plain"] and r[key] == M(("main",), ("Other " + label,), ("k@x.test",)), r)
    r, said = read({" a b~!@x.test ": ["main"], "O'Neil (2)": {"boards": ["main"], "aliases": [GREEK, "Ren" + E]}})
    check("ascii: every printable ASCII key is fine, and an alias or a spelling outside ASCII is no matter", said == [] and r["O'Neil (2)"].aliases == (GREEK, "Ren" + E), (r, said))
    r, said = read({"Ren" + E: [], "REN" + chr(0xC9): ["main"]})
    check("ascii: a key that is not read (a second spelling of one name) is told once, as that", len(said) == 2 and sum(NOT_ASCII in n for n in said) == 1 and sum("only the first is a member" in n for n in said) == 1, said)
    p_ascii = write({"Ren" + E: ["main"]})
    dlog._told.clear()
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        on_main = dmem.people(cfgd_of(p_ascii))
    check("ascii: the board logs the warning like the other notes, and the member is on the board", [n for n, _a, _e in on_main] == ["Ren" + E] and err.getvalue().count(NOT_ASCII) == 1 and err.getvalue().startswith("board behind a front door: members_file: the key "), (on_main, err.getvalue()))

    # ---- a blank alias or address, or one that is no text, is told
    r, said = read({"ann": {"boards": ["main"], "aliases": ["", "  ", 5, None, "AA"], "emails": [7, " ", {"x": 1}, "a@x.test"]}})
    check("dropped: blank and non-text aliases and addresses are not read", r["ann"] == M(("main",), ("AA",), ("a@x.test",)), r)
    check("dropped: and each is a note that says which and why", sorted(said) == sorted(
          ["members_file: an alias of 'ann' is blank, so it is not read"] * 2 + ["members_file: an alias of 'ann' is not text, so it is not read"] * 2
          + ["members_file: an entry of the emails of 'ann' is not text, so it is not read"] * 2 + ["members_file: an entry of the emails of 'ann' is blank, so it is not read"]), said)
    r, said = read({"ann": {"boards": ["main"], "aliases": ["AA", " AA "], "emails": ["a@x.test", "A@x.test"]}, "bo": {"boards": ["main"]}})
    check("dropped: a repeat inside one entry, and lists that are not there, are nothing to tell", said == [], said)

    # ---- behind_door_members.people / members
    cfgd = tomllib.loads
    def table(path, board="main", extra=""):
        return cfgd(f'[behind_frontdoor]\nmembers_file = "{path}"\nboard_name = "{board}"\n{extra}')
    people = dmem.people(table(p))
    check("people: the board's members in the file's order, each with aliases and addresses",
          people == (("alice@example.test", (), ("alice@example.test",)), ("Pat", ("PJ", "H"), ("pat@example.test", "pat2@example.test")), ("dave@example.test", (), ("dave@example.test",))), people)
    check("people: members() is the names of people()", dmem.members(table(p)) == tuple(n for n, _a, _e in people))
    check("people: another board reads the same file for itself", [n for n, _a, _e in dmem.people(table(p, "barn"))] == ["alice@example.test", "bob"])
    check("people: a board that does not read its members from a front door is None", dmem.people(cfgd("[auth]\nmode = 'off'\n")) is None and dmem.members(cfgd("[auth]\nmode = 'off'\n")) is None)
    check("people: a file that cannot be read lists nobody", dmem.people(table(os.path.join(T, "none.json"))) == ())
    p_case = write({"Alice@x.test": ["main"], "alice@x.test": ["main"], "zed": ["main"]})
    check("people: two keys that differ only in case are one member, the first", [n for n, _a, _e in dmem.people(table(p_case))] == ["Alice@x.test", "zed"])

    # ---- the board's log says what was dropped
    p_log = write({"ann": {"boards": ["main"], "aliases": ["Cat", ""], "emails": ["a@x.test", "nope"]}, "cat": ["main"], "CAT": ["barn"]})
    dlog._told.clear()
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        dmem.people(table(p_log)); dmem._cache.clear(); dmem.people(table(p_log))
    lines = err.getvalue().splitlines()
    wanted = ("members_file lists 'CAT' and 'cat'", "an alias of 'ann' is blank", "an entry of the emails of 'ann' has no @", "an alias of 'ann' is already 'cat'")
    check("log: the board's log says each thing dropped from the members file, once however often the file is read",
          len(lines) == len(wanted) and all(l.startswith("board behind a front door: members_file") for l in lines) and all(sum(w in l for l in lines) == 1 for w in wanted), lines)

    # ---- members.build
    built = mem.build(table(p))
    by_name = {x.name: x for x in built}
    how = by_name["Pat"]
    check("build: a person is named by the key, with the aliases and addresses the file gives", (how.name, how.aliases, how.emails) == ("Pat", ("PJ", "H"), ("pat@example.test", "pat2@example.test")), how)
    check("build: the older address-keyed form builds the person it always built", (by_name["alice@example.test"].name, by_name["alice@example.test"].emails, by_name["alice@example.test"].aliases) == ("alice@example.test", ("alice@example.test",), ()))
    saved_members = mem.members
    mem.members = lambda: built
    try:
        check("build: person_of_email finds each of a person's addresses, and not another", mem.person_of_email("pat@example.test") is how and mem.person_of_email("pat2@example.test") is how and mem.person_of_email("pat3@example.test") is None)
        check("build: person_of finds the name and an alias, in any case", mem.person_of("pat") is how and mem.person_of("pj") is how and mem.person_of(" H ") is how and mem.person_of("zzz") is None)
        check("build: signed_in names the person for any of their addresses", mem.signed_in("pat2@example.test") is how)
        folded = mem.build(table(write({"ann": {"boards": ["main"], "aliases": ["Bob  Lee", SS]}, "Bob Lee": ["main"], SHARP: ["main"]})))
        mem.members = lambda: folded
        check("build: a name looked up on the board is the member whose key it is, never an earlier member's spelling of it", [getattr(mem.person_of(w), "name", None) for w in ("bob lee", "Bob  Lee", SS, SHARP)] == ["Bob Lee", "Bob Lee", SHARP, SHARP], folded)
        mem.members = lambda: built

        # ---- oauth._who on a board behind a door
        import fastmcp.server.dependencies as deps
        from fastmcp.exceptions import ToolError
        from stackshot.web.auth import oauth
        import types
        saved_dep, saved_mod = deps.get_http_request, oauth._door_settings
        oauth._door_settings = types.SimpleNamespace(settings=lambda cfg=None: saved_mod.settings(cfg) if cfg else dset.Settings(identity=True))      # the running board checks identities; a made-up table is read as written
        class Req:
            def __init__(self, who): self.scope = {door.SCOPE_KEY: who} if who is not None else {}
        def who_of(identity):
            deps.get_http_request = lambda: Req(identity)
            try:
                return oauth._who()
            except ToolError as e:
                return f"ERR {e}"
        try:
            check("who: a member's name is answered with one of the person's addresses (the first, when it was not an address)", who_of("Pat") == "pat@example.test", who_of("Pat"))
            check("who: an address that is not a key is refused (the door signs the key)", who_of("pat2@example.test").startswith("ERR Refused: "), who_of("pat2@example.test"))
            check("who: an address key is answered as it is", who_of("alice@example.test") == "alice@example.test")
            check("who: a name that is nobody's is refused with the sentence", who_of("Mallory").startswith("ERR Refused: Mallory is not allowed on this board"), who_of("Mallory"))
            check("who: an address that is nobody's is refused", who_of("mallory@example.test").startswith("ERR Refused: "), who_of("mallory@example.test"))
            check("who: a request with no identity is refused with the door's sentence", who_of(None) == f"ERR {door.NO_IDENTITY}", who_of(None))
            check("who: an alias is refused: the signed identity is the key, never another name", who_of("PJ").startswith("ERR Refused: "), who_of("PJ"))
            check("who: another case of a key is refused, as the door itself would", who_of("pat").startswith("ERR Refused: "), who_of("pat"))
            # the reviewer's cases: an alias or address of one member never takes another's signed identity
            for label, obj, signed, want in (
                    ("an alias equal to another's key", {"alice": {"boards": ["main"], "aliases": ["bob"], "emails": ["a@x.test"]}, "bob": {"boards": ["main"], "emails": ["b@x.test"]}}, "bob", "b@x.test"),
                    ("an address equal to another's key", {"ann": {"boards": ["main"], "emails": ["bo@x.test"]}, "bo@x.test": ["main"]}, "bo@x.test", "bo@x.test"),
                    ("an emails entry equal to another's key", {"ann": {"boards": ["main"], "emails": ["bo"]}, "bo": ["main"]}, "bo", "bo")):
                these = mem.build(table(write(obj)))
                mem.members = lambda these=these: these
                check(f"who: {label} does not take the call", who_of(signed) == want, (who_of(signed), these))
            second = mem.build(table(write({"b@x.test": {"boards": ["main"], "emails": ["a@x.test", "b@x.test"]}})))
            mem.members = lambda: second
            check("who: a signed address key listed second in its own emails is answered as signed, not as the first address", who_of("b@x.test") == "b@x.test", (who_of("b@x.test"), second))
            mem.members = lambda: built
            p_none = mem.build(table(write({"nobody": {"boards": ["main"]}})))
            mem.members = lambda: p_none
            check("who: a member with a name and no address is answered with the signed name", who_of("nobody") == "nobody", who_of("nobody"))
            mem.members = lambda: mem.build(table(os.path.join(T, "gone.json")))
            check("who: the placeholder of an unreadable file is nobody, even for its own name", who_of(mem.PLACEHOLDER).startswith("ERR Refused: "), who_of(mem.PLACEHOLDER))
            mem.members = lambda: built
        finally:
            deps.get_http_request, oauth._door_settings = saved_dep, saved_mod
    finally:
        mem.members = saved_members

    # ---- naming alone, where the members file is not there at all
    import fastmcp.server.dependencies as deps
    from fastmcp.exceptions import ToolError
    from stackshot.core import config as cfgmod
    from stackshot.model import owner_steps, states
    from stackshot.web.auth import oauth

    MAIL = "robin@example.test"


    def running(path, instance={"owner": "Robin", "owner_aliases": ["Rob"]}, board="main"):
        table = {"members_file": path, "identity_secret_file": os.path.join(T, "identity.key")}
        if board is not None:
            table["board_name"] = board
        return {"instance": dict(instance), "auth": {"allowed_emails": [MAIL]}, "behind_frontdoor": table}


    def refused(identity):
        """Whether a tool call signed as `identity` is refused by the sign-in's own check."""
        class Req:
            scope = {door.SCOPE_KEY: identity}
        saved_dep, deps.get_http_request = deps.get_http_request, lambda: Req()
        try:
            oauth._who(); return False
        except ToolError:
            return True
        finally:
            deps.get_http_request = saved_dep


    def named():
        return (mem.names(), sorted(mem.names_cf()), [getattr(mem.person_of(w), "name", None) for w in ("robin", "ROB")],
                [getattr(mem.opener_person(l), "name", None) for l in ("Robin: sign it", "Rob to sign it")])


    NOBODY = ([], [mem.PLACEHOLDER], [None, None], [None, None])


    def closed(label):
        """Nobody is a member and nobody signs in, whatever the naming says."""
        got = ([(p.name, p.declared, p.emails) for p in mem.members()], dmem.people(), mem.emails(), mem.person_of_email(MAIL), mem.signed_in(MAIL).name,
               [w for w in ("Robin", "Rob", MAIL, mem.PLACEHOLDER) if not refused(w)])
        check(f"absent file: {label}: no member, no sign-in address, and every call is refused", got == ([(mem.PLACEHOLDER, False, ())], (), [], None, mem.PLACEHOLDER, []), got)


    saved_cfg = cfgmod.CFG
    locked = []
    try:
        for label, path in (("no file", os.path.join(T, "absent.json")), ("no folder either", os.path.join(T, "no-folder", "members.json"))):
            cfgmod.CFG = running(path)
            check(f"absent file: {label}: it counts as absent", dmem.members_file_absent() is True)
            got = named()
            check(f"absent file: {label}: the configured owner and aliases are the names a line is read against",
                  got == (["Robin", "Rob"], ["rob", "robin", mem.PLACEHOLDER], ["Robin", "Robin"], ["Robin", "Robin"]), got)
            check(f"absent file: {label}: `you:` is the owner, anyone else and prose are nobody", getattr(mem.opener_person("you: sign it"), "name", None) == "Robin"
                  and mem.opener_person("Mallory: sign it") is None and mem.opener_person("Robin approved it") is None and mem.person_of("Mallory") is None)
            parsed = (states.next_names_owner("- Rob: sign the form"), states.next_names_owner("my-agent: build it"), owner_steps.is_named("Robin: sign the form"), owner_steps.is_named("my-agent: build it"), cfgmod.owner_names())
            check(f"absent file: {label}: the step parsers know the owner's lines", parsed == ("Robin", "", True, False, ["Robin", "Rob"]), parsed)
            closed(label)

        # what is there and cannot be used is not absent: it names nobody, as before
        folder = os.path.join(T, "a-folder.json"); os.mkdir(folder)
        link = os.path.join(T, "dangling.json"); os.symlink(os.path.join(T, "nothing-there"), link)
        loop = os.path.join(T, "loop"); os.symlink(loop, loop)
        plain = write("{}")
        unusable = [("not valid JSON", write("{broken")), ("an empty file", write("")), ("a JSON list", write("[]")), ("an empty object", write("{}")), ("a folder", folder),
                    ("a link to nothing", link), ("a path through a file", os.path.join(plain, "members.json")), ("a path through a link that loops", os.path.join(loop, "members.json")),
                    ("members of another board only", write({"Robin": ["barn"]}))]
        if os.geteuid() != 0:
            shut = write({"Robin": ["main"]}); os.chmod(shut, 0)
            hidden = os.path.join(T, "shut-folder"); os.mkdir(hidden); os.chmod(hidden, 0); locked.append(hidden)
            unusable += [("a file nobody may read", shut), ("a path inside a folder nobody may enter", os.path.join(hidden, "members.json"))]
        for label, path in unusable:
            cfgmod.CFG = running(path)
            dmem._cache.clear()
            with contextlib.redirect_stderr(io.StringIO()):
                got = (dmem.members_file_absent(), named())
                check(f"absent file: {label} is not absent: the configured owner names nobody", got == (False, NOBODY), got)
                closed(label)
        cfgmod.CFG = running(os.path.join(T, "nul" + chr(0) + "byte"))
        check("absent file: a path no system call takes is not absent", dmem.members_file_absent() is False)      # the members' own reader does not take such a path either, so nothing else is asked
        cfgmod.CFG = running(write({"Pat": ["main"]}))
        dmem._cache.clear()
        got = (dmem.members_file_absent(), mem.names(), mem.person_of("Robin"), mem.opener_person("Robin: x"), refused("Robin"), refused("Pat"))
        check("absent file: a file that lists a member names that member alone, never the configured owner", got == (False, ["Pat"], None, None, True, False), got)

        gone = os.path.join(T, "nothing.json")
        for label, cfg in (("no board_name", running(gone, board=None)), ("a board_name that is no name", running(gone, board="no/name")), ("a members_file that is no path", running(7)),
                           ("an empty members_file", running(""))):
            cfgmod.CFG = cfg
            with contextlib.redirect_stderr(io.StringIO()):
                got = (dmem.members_file_absent(), mem.names(), mem.person_of("Robin"))
            check(f"absent file: a table with {label} names nobody", got == (False, [], None), got)
        cfgmod.CFG = running(gone, instance={})
        check("absent file: with no owner and no alias configured there is nobody to name", named() == NOBODY, named())
        cfgmod.CFG = running(gone, instance={"owner_aliases": ["Rob"]})
        got = (mem.names(), getattr(mem.person_of("rob"), "name", None), getattr(mem.person_of("rob"), "declared", None), getattr(mem.opener_person("Rob: x"), "name", None))
        check("absent file: aliases alone are read, for the unnamed owner", got == (["Rob"], mem.PLACEHOLDER, False, mem.PLACEHOLDER), got)
        cfgmod.CFG = {"instance": {"owner": "Robin", "owner_aliases": ["Rob"]}}
        got = (dmem.members_file_absent(), mem.names(), mem.naming() == mem.members())
        check("absent file: a board that reads no members file is as it was", got == (False, ["Robin", "Rob"], True), got)

        # the answer follows the file as it comes and goes
        comes = os.path.join(T, "comes-and-goes.json")
        cfgmod.CFG = running(comes)
        first = mem.names()
        with open(comes, "w") as f:
            json.dump({"Pat": ["main"]}, f)
        second = mem.names()
        os.remove(comes)
        third = mem.names()
        check("absent file: the file appearing and going is read at the next call", (first, second, third) == (["Robin", "Rob"], ["Pat"], ["Robin", "Rob"]), (first, second, third))

        # where the config names a registry database the file is no source: its absence is not "absent", so the configured owner is never added as an extra person
        cfgmod.CFG = running(os.path.join(T, "database-only.json"))
        cfgmod.CFG["registry_database"] = {"host": "127.0.0.1", "port": 1, "dbname": "registry", "user": "registry"}
        dmem._cache.clear()
        with contextlib.redirect_stderr(io.StringIO()):
            got = (dmem.members_file_absent(), mem.names(), mem.naming() == mem.members())
        check("absent file: with a registry database named, no file is not absent and the owner is not added", got[0] is False and "Robin" not in got[1] and "Rob" not in got[1], got)
    finally:
        cfgmod.CFG = saved_cfg
        for d in locked:
            os.chmod(d, 0o700)

    # ---- what a missing members file says: a tool that only reads the config is quiet, the board server is not; a file that is there and fails says so in both
    def said_for(path, server):
        saved = cfgmod.CFG, dlog._SERVING
        cfgmod.CFG, dlog._SERVING = running(path), server
        dlog._told.clear(); dmem._cache.clear()
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                dmem.people()
        finally:
            cfgmod.CFG, dlog._SERVING = saved
            dlog._told.clear()
        return err.getvalue()


    gone_file = os.path.join(T, "never-held.json")
    got = said_for(gone_file, False)
    check("quiet: a missing members file says nothing to a process that only reads the config", got == "", got)
    got = said_for(gone_file, True)
    check("quiet: a missing members file is said by the board server", got.startswith("board behind a front door: members_file ") and "cannot be read" in got, got)
    for label, path in (("a folder", os.path.join(T, "a-folder.json")), ("a file that is not JSON", write("{broken")), ("a link to nothing", os.path.join(T, "dangling.json"))):
        for server in (False, True):
            got = said_for(path, server)
            check(f"quiet: {label} is said{' by the board server' if server else ' by a process that only reads the config'}", got.startswith("board behind a front door: members_file ") and got.count(chr(10)) == 1, got)
    dlog.serving()
    check("quiet: serving() marks the process as the server", dlog._SERVING is True)
    dlog._SERVING = False

    # ---- a Windows client: os has no O_NONBLOCK (nor O_NOCTTY, O_NOFOLLOW, O_DIRECTORY), so a file is still read
    _WIN_ATTRS = ("O_NONBLOCK", "O_NOCTTY", "O_NOFOLLOW", "O_DIRECTORY")
    _gone = {a: getattr(os, a) for a in _WIN_ATTRS if hasattr(os, a)}
    try:
        for a in _gone:
            delattr(os, a)
        for label, text in (("a members file", json.dumps(FILE)), ("a secret file", "s3cret-value-for-test\n")):
            wp = write(text); os.chmod(wp, 0o600)
            got = files._read_text(wp, label)
            check(f"windows: {label} is read without os.O_NONBLOCK", got == text, got[:40])
    finally:
        for a, v in _gone.items():
            setattr(os, a, v)

    # the puller's import chain (the transcript reader reads the owner through the members file) on a process with none of those attributes or fcntl
    _probe = (
        "import os, sys\n"
        "for a in %r:\n    if hasattr(os, a): delattr(os, a)\n" % (_WIN_ATTRS,)
        + "sys.modules['fcntl'] = None\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import stackshot.fleet.client, stackshot.core.config, stackshot.model.said, stackshot.core.instance\n"
        "print('imported')\n")
    import subprocess
    _r = subprocess.run([sys.executable, "-c", _probe, STACK], cwd=T, capture_output=True, text=True, timeout=120)
    check("windows: the puller's import chain loads with no os.O_NONBLOCK and no fcntl", _r.returncode == 0 and "imported" in _r.stdout, (_r.stderr or _r.stdout)[-500:])


    if fails:
        print(f"\n{len(fails)} failures in {len(ran)} checks"); sys.exit(1)
    print(f"ok: front door members scenario, {len(ran)} checks")


def part_frontdoor_signin_boards():
    """tests/frontdoor_checks_scenario.py: the sign-in service asks more than one board (`[frontdoor_signin] board_verify_urls`).

Hermetic: no socket and no process. Two stand-in boards, "north" (the `board_verify_url` one) and "south" (named in `board_verify_urls`), answer the service's token check through
an in-process transport; the service is called as an ASGI app. Fixture names and addresses only; one scratch folder (tests/_scratch.py).

Covers:
  * the settings: no `board_verify_urls` reads as no other board (the default, unchanged); a table of name = URL is read in order; a value that is no URL, and a key that is no table, is
    told in the config notes and skipped; a URL that is not the loopback address is told;
  * a token of the first board is answered by it alone (the second board is not asked); a token only the second board knows is accepted, and the member is found by the address it names;
  * a token neither board knows is 401 with the first board's WWW-Authenticate text; with no token it is 401 and the second board is not asked;
  * a second board that does not answer, for a token the first board refused, makes the answer 503 (never 401); a second board that is down does not touch a token the first accepts;
  * with no `board_verify_urls` a token of the second board is 401 (what it did before);
  * the token the service sends to the second board is the caller's, signed with the same verify secret.

    tests/run-suite frontdoor_checks       -> exit 0 / 1"""
    import asyncio, json, os, pathlib, sys, traceback
    from dataclasses import replace
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch

    import httpx
    from stackshot.core import frontdoor_signin_config as sc
    from stackshot.frontdoor import signin

    tmp = _scratch.mkdtemp(prefix="signin-boards-"); T = pathlib.Path(tmp)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""), flush=True)


    NORTH, SOUTH = "http://127.0.0.1:18001/frontdoor/verify", "http://127.0.0.1:18002/frontdoor/verify"
    WWW = 'Bearer error="invalid_token", resource_metadata="https://north.example.org/.well-known/oauth-protected-resource/mcp"'
    SFILE = T / "verify.key"
    fd = os.open(SFILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("verify-secret-0123456789abcdef\n")
    MEMBERS = T / "members.json"
    MEMBERS.write_text(json.dumps({"user-n": {"boards": ["north"], "emails": ["user-n@example.org"]}, "user-s": {"boards": ["south"], "emails": ["user-s@example.org"]}}))


    class Boards:
        """Two stand-in boards behind one transport: `tokens[url]` is {token: address}; `down` is the set of urls that raise; `seen` the urls asked, in order."""
        def __init__(self):
            self.tokens = {NORTH: {"north-token": "user-n@example.org"}, SOUTH: {"south-token": "user-s@example.org"}}
            self.down: set[str] = set(); self.seen: list[str] = []; self.sent: list[dict] = []

        def handle(self, request: httpx.Request) -> httpx.Response:
            url = str(request.url); self.seen.append(url)
            self.sent.append({"url": url, "auth": request.headers.get("authorization"), "signed": bool(request.headers.get("x-stackshot-verify"))})
            if url in self.down:
                raise httpx.ConnectError("down")
            auth = request.headers.get("authorization") or ""
            token = auth.split(" ", 1)[1] if auth.lower().startswith("bearer ") else ""
            who = self.tokens[url].get(token)
            if who is None:
                return httpx.Response(401, headers={"WWW-Authenticate": WWW} if url == NORTH else {}, content=b'{"error": "invalid_token"}')
            return httpx.Response(200, content=json.dumps({"email": who, "via": "google"}).encode())


    async def rig(boards, more):
        s = replace(sc.parse({})[0], present=True, port=1, board_verify_url=NORTH, verify_secret_file=str(SFILE), members_file=str(MEMBERS), timeout_seconds=1.5, cache_seconds=0.0, more_boards=more)
        client = httpx.AsyncClient(transport=httpx.MockTransport(boards.handle), follow_redirects=False)
        app, svc = signin.build(s, client)
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://signin.invalid")
        return http, svc


    async def get(http, token=None):
        return await http.get("/verify", headers={"Authorization": f"Bearer {token}"} if token is not None else {})


    async def run_service():
        both = (("south", SOUTH),)
        b = Boards(); http, svc = await rig(b, both)
        try:
            r = await get(http, "north-token")
            check("first board's token: accepted", r.status_code == 200 and r.headers.get("x-verified-user") == "user-n", (r.status_code, dict(r.headers)))
            check("first board's token: the second board is not asked", b.seen == [NORTH], b.seen)
            b.seen.clear()
            r = await get(http, "south-token")
            check("second board's token: accepted as its member", r.status_code == 200 and r.headers.get("x-verified-user") == "user-s", (r.status_code, dict(r.headers)))
            check("second board's token: asked of the first board, then the second", b.seen == [NORTH, SOUTH], b.seen)
            check("second board's token: the caller's token, signed, goes to the second board", b.sent[-1] == {"url": SOUTH, "auth": "Bearer south-token", "signed": True}, b.sent[-1])
            b.seen.clear()
            r = await get(http, "nobody-token")
            check("a token no board knows: 401 with the first board's WWW-Authenticate", r.status_code == 401 and r.headers.get("www-authenticate") == WWW, (r.status_code, dict(r.headers)))
            b.seen.clear()
            r = await get(http)
            check("no token: 401, the second board is not asked", r.status_code == 401 and b.seen == [NORTH], (r.status_code, b.seen))
            b.down.add(SOUTH); b.seen.clear()
            r = await get(http, "nobody-token")
            check("second board down, a token the first refused: 503, never 401", r.status_code == 503 and "x-verified-user" not in r.headers, r.status_code)
            r = await get(http, "north-token")
            check("second board down, a token the first accepts: still 200", r.status_code == 200 and r.headers.get("x-verified-user") == "user-n", r.status_code)
        finally:
            await http.aclose(); await svc.aclose()
        b = Boards(); http, svc = await rig(b, ())
        try:
            r = await get(http, "south-token")
            check("no board_verify_urls: the second board's token is 401, only the first board is asked", r.status_code == 401 and b.seen == [NORTH], (r.status_code, b.seen))
        finally:
            await http.aclose(); await svc.aclose()


    def settings_part():
        s, notes = sc.parse({})
        check("settings: no table is not present", not s.present and s.more_boards == () and notes == [])
        base = {"board_verify_url": NORTH, "verify_secret_file": str(SFILE), "members_file": str(MEMBERS), "identity_secret_file": str(SFILE)}
        s, notes = sc.parse({"frontdoor_signin": dict(base)})
        check("settings: no board_verify_urls reads as no other board", s.present and s.more_boards == (), s.more_boards)
        s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": {"south": SOUTH, "east": "http://127.0.0.1:18003/frontdoor/verify"}}})
        check("settings: a table of name = URL is read in order", s.more_boards == (("south", SOUTH), ("east", "http://127.0.0.1:18003/frontdoor/verify")), s.more_boards)
        check("settings: a blocking list is not widened by it", sc.blocking(s) == [], sc.blocking(s))
        s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": {"south": "not a url", "east": SOUTH}}})
        check("settings: a bad URL is told and skipped", s.more_boards == (("east", SOUTH),) and any("board_verify_urls.south" in n for n in notes), (s.more_boards, notes))
        s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": "x"}})
        check("settings: a value that is no table is told", s.more_boards == () and any("board_verify_urls is not a table" in n for n in notes), notes)
        s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": {"south": "http://board.example.org/frontdoor/verify"}}})
        check("settings: a URL off the loopback is told", any("not the loopback address" in n for n in notes), notes)


    def main():
        settings_part()
        asyncio.run(run_service())


    if __name__ == "__main__":
        try:
            main()
        except BaseException as e:      # noqa: BLE001
            traceback.print_exc(); fails.append(f"crash: the run: {type(e).__name__}")
        print(("ok" if not fails else "FAILED") + f": sign-in boards scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
        sys.exit(1 if fails else 0)


def part_frontdoor_verify():
    """Scenario test for the board's token check for the sign-in service (`GET /frontdoor/verify`, `web/routes/door_verify.py`, the `verify_secret_file` key of `[behind_frontdoor]`).

Offline and hermetic, one process: made-up config tables, a stand-in `mcp` whose `custom_route` collects the route and whose `auth.verify_token` answers from a table, and the route's endpoint called
with a request built by hand. No port, no store. The real provider is not used here: part `verify` of `frontdoor_board_scenario.py` boots a real board with its own provider and asks the route about the
portal's token and tokens the provider does not know (no suite makes Google's own check of a grant).

Covers:
  * the settings: the key alone turns the check on and nothing else (no identity check, no members); a value that is no path is not "off" and is told; a file group or others can read is told; the table
    that is no table answers no check and says so; `Settings` keeps the old keys' meaning (a table without the key reads as before);
  * `check_verify`: a header signed under the verify secret passes inside the replay window; none, another secret, an altered one, an old one, one dated ahead, an empty value, the identity secret
    (a different file) and a signed identity of a person (a value that is not the check's own) are each refused with the sentence, and no sentence holds a secret; a secret that cannot be read refuses;
    a rotated secret applies to the next call; a board that checks identities with the same value in both secret files refuses a correctly signed check with its own sentence and logs why (an unsigned or
    wrongly signed one is told what it always was), and answers once the two differ;
  * the bearer: the route asks about exactly the token the MCP library's own bearer middleware (`BearerAuthBackend`) reads from the same header, for each spelling of it;
  * the route: only on a board that offers the check (otherwise nothing is registered); the gate comes before the token (a bad header answers 403 whatever the bearer is, and the route does not ask the
    library about it); a 401 carries the `WWW-Authenticate` of the app's own guarded route (its form for no `Authorization` header and for a refused one), 503, 404, 403 and 200 carry none, and an
    app with no such route still answers 401, without the header;
    a good token is 200 with the address in lower case and `via`, and nothing else; the portal's token says `portal`; no bearer, an empty one, `Basic` and an unknown token are 401 `invalid_token`;
    a token with no address is 401; a check that raises is 503, never 401; a board with no auth object answers 404 to a signed request; every answer is `no-store`; no answer holds the token.

    tests/run-suite frontdoor_checks       -> exit 0 / 1"""
    import asyncio, contextlib, io, json, os, sys, tempfile, tomllib
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch

    from fastmcp.server.auth.middleware import RequireAuthMiddleware
    from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend
    from pydantic import AnyHttpUrl
    from starlette.applications import Starlette
    from starlette.requests import HTTPConnection
    from starlette.routing import Route

    from stackshot.core import behind_door as door, behind_door_log as dlog, behind_door_settings as dset, frontdoor_identity as ident
    from stackshot.web.routes import door_verify as route

    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))


    T = _scratch.mkdtemp(prefix="doorverify-")
    SECRET, OTHER, IDSECRET = "verify-secret-0123456789abcdef", "another-secret-0123456789abc", "identity-secret-0123456789abcd"


    def secret_file(name, value, mode=0o600):
        p = os.path.join(T, name)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w") as f:
            f.write(value + "\n")
        os.chmod(p, mode)
        return p


    VFILE, IFILE = secret_file("verify.key", SECRET), secret_file("identity.key", IDSECRET)
    cfgd = tomllib.loads
    HEADER, WORD = "x-stackshot-verify", "token-check"      # the wire as the sign-in service writes it: literals, never the board's constants
    sign = lambda secret=SECRET, who=WORD, now=None: ident.sign(secret.encode(), who, now=now)
    TABLE = f'[behind_frontdoor]\nverify_secret_file = "{VFILE}"\nidentity_max_age_seconds = 120\n'
    CFG = cfgd(TABLE)

    # ---- 1. the settings
    s, n = dset.parse(cfgd('[behind_frontdoor]\nverify_secret_file = "/v"\n'))
    check("settings: the key alone offers the check and checks no identity and reads no members", s.verify and s.verify_file == "/v" and not s.identity and not s.members and n == [], (s, n))
    s, n = dset.parse(cfgd('[behind_frontdoor]\nidentity_secret_file = "/k"\nmembers_file = "/m"\nboard_name = "main"\n'))
    check("settings: a table without the key offers no check", not s.verify and s.verify_file == "" and n == [], (s, n))
    check("settings: no table at all offers none", dset.parse(cfgd("[auth]\nmode = 'off'\n"))[0] == dset.Settings() and not dset.Settings().verify)
    s, n = dset.parse(cfgd("[behind_frontdoor]\nverify_secret_file = 5\n"))
    check("settings: a verify_secret_file that is no path still offers the check (never off) and the notes say it answers none", s.verify and s.verify_file == "" and any("answers no token check" in x for x in n), (s, n))
    s, n = dset.parse(cfgd("behind_frontdoor = 3\n"))
    check("settings: a table that is no table offers the check, and the notes say so", s.verify and any("answers no token check" in x for x in n), (s, n))
    pub = secret_file("pub.key", "a-group-readable-secret-0123456789", 0o644)
    n = dset.notes(cfgd(f'[behind_frontdoor]\nverify_secret_file = "{pub}"\n'))
    check("settings: a verify secret group or others can read is told", any("verify_secret_file" in x and pub in x for x in n), n)
    check("settings: a good file has nothing to tell", dset.notes(CFG) == [], dset.notes(CFG))

    # ---- 2. the check of one signed header
    ok = door.check_verify(sign(), CFG)
    check("check: a header that signs token-check under the verify secret passes", ok.who == WORD and not ok.refusal, ok)
    for label, value, want in (
            ("no header", None, door.NO_VERIFY), ("an empty header", "", door.NO_VERIFY), ("a blank header", "   ", door.NO_VERIFY),
            ("another secret", sign(OTHER), door.BAD_VERIFY),
            ("the identity secret (a different file)", sign(IDSECRET), door.BAD_VERIFY),
            ("a person's signed identity (not the check's own words)", sign(who="alice@example.test"), door.BAD_VERIFY),
            ("an old one (400 s, window 120 s)", sign(now=__import__("time").time() - 400), door.BAD_VERIFY),
            ("one dated 300 s ahead", sign(now=__import__("time").time() + 300), door.BAD_VERIFY),
            ("a signature cut short", sign()[:-1], door.BAD_VERIFY),
            ("not a signed value", "v1.nonsense", door.BAD_VERIFY)):
        r = door.check_verify(value, CFG)
        check(f"check: {label} is refused with the sentence, which tells no secret", r.who == "" and r.refusal == want and SECRET not in r.refusal and OTHER not in r.refusal, r)
    v = sign(); p = v.split(".")
    r = door.check_verify(".".join([p[0], ident._b64(b"someone-else"), p[2], p[3]]), CFG)
    check("check: an altered identity under the old signature is refused", r.refusal == door.BAD_VERIFY, r)
    r = door.check_verify(sign(now=__import__("time").time() - 100), CFG)
    check("check: a header 100 s old passes inside the 120 s window", r.who == door.VERIFY_WHO, r)
    missing = cfgd(f'[behind_frontdoor]\nverify_secret_file = "{T}/none.key"\n')
    r = door.check_verify(sign(), missing)
    check("check: a secret that is missing refuses every request with its own sentence", r.refusal == door.NO_VERIFY_SECRET and "none.key" not in r.refusal, r)
    r = door.check_verify(sign(), cfgd(f'[behind_frontdoor]\nverify_secret_file = "{pub}"\n'))
    check("check: a secret group or others can read is not used", r.refusal == door.NO_VERIFY_SECRET, r)
    secret_file("verify.key", OTHER)
    check("check: a rotated secret applies to the next request, the old header is refused and the new one passes",
          door.check_verify(sign(), CFG).refusal == door.BAD_VERIFY and door.check_verify(sign(OTHER), CFG).who == door.VERIFY_WHO)
    secret_file("verify.key", SECRET)

    # ---- 2b. the verify secret and the identity secret must differ
    def both(identity_file, verify_file=VFILE):
        return cfgd(f'[behind_frontdoor]\nidentity_secret_file = "{identity_file}"\nverify_secret_file = "{verify_file}"\nidentity_max_age_seconds = 120\n')


    def checked(value, table):
        """(the check, the lines it logged), with nothing told before."""
        dlog._told.clear()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            r = door.check_verify(value, table)
        return r, err.getvalue().splitlines()


    r, log = checked(sign(), both(IFILE))
    check("same secret: two secrets that differ pass, and nothing is logged", r.who == WORD and log == [], (r, log))
    SAME = secret_file("identity-same.key", SECRET)
    padded = secret_file("identity-padded.key", "\n  " + SECRET + "  \nsecond line")
    for label, table in (("another file with the same value", both(SAME)), ("the same file for both", both(VFILE)), ("the same value with white space around it", both(padded))):
        r, log = checked(sign(), table)
        check(f"same secret: {label} refuses a correctly signed check with the sentence, which holds no secret", r == door.Check(refusal=door.SAME_SECRET) and r.refusal.startswith("refused: ") and SECRET not in r.refusal, r)
        check(f"same secret: {label} is logged once, saying why, with no secret",
              len(log) == 1 and "verify_secret_file and identity_secret_file hold the same value" in log[0] and SECRET not in log[0], log)
    r, log = checked(None, both(SAME))
    r2, log2 = checked(sign(OTHER), both(SAME))
    check("same secret: an unsigned or wrongly signed check is told what it always was, and nothing of the two secrets", (r.refusal, r2.refusal, log, log2) == (door.NO_VERIFY, door.BAD_VERIFY, [], []), (r, r2, log, log2))
    secret_file("identity-same.key", IDSECRET)
    r, log = checked(sign(), both(SAME))
    check("same secret: once the identity file holds another value the next check passes", r.who == WORD and log == [], (r, log))
    r, log = checked(sign(), both(f"{T}/no-identity.key"))
    check("same secret: an identity secret that cannot be read is not the same one: the check passes (the identity check refuses every call by itself)", r.who == WORD, (r, log))

    # ---- 3. the route
    class Token:
        def __init__(self, claims): self.claims = claims; self.token = "x"


    class Auth:
        def __init__(self, table): self.table, self.calls = table, []

        async def verify_token(self, token):
            self.calls.append(token)
            got = self.table.get(token)
            if isinstance(got, Exception):
                raise got
            return got


    class Mcp:
        def __init__(self, auth): self.auth, self.routes = auth, {}

        def custom_route(self, path, methods):
            def deco(fn):
                self.routes[(path, tuple(methods))] = fn
                return fn
            return deco


    TABLE_OF_TOKENS = {
        "good-google": Token({"email": "Alice@Example.Test", "sub": "1", "name": "Alice", "picture": "p"}),
        "good-portal": Token({"email": "owner@example.test", "via": "portal"}),
        "no-address": Token({"sub": "2"}),
        "empty-address": Token({"email": "  "}),
        "boom": RuntimeError("Google is down: https://secret.example/token=abc"),
    }


    def call(mcp, headers, path="/frontdoor/verify", app=None):
        from starlette.requests import Request
        scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"", "headers": [(k.lower().encode(), v.encode("latin-1")) for k, v in headers.items()], "server": ("127.0.0.1", 1), "scheme": "http", **({"app": app} if app is not None else {})}
        fn = mcp.routes[("/frontdoor/verify", ("GET",))]
        resp = asyncio.run(fn(Request(scope)))
        return resp.status_code, resp.body.decode(), {k.lower(): v for k, v in resp.headers.items()}


    def offered(table_cfg, auth):
        """A board's route table under the config `table_cfg` (the running config is replaced for the call)."""
        saved = dset.settings
        dset.settings = lambda cfg=None: saved(table_cfg)
        try:
            m = Mcp(auth); route.register(m); return m
        finally:
            dset.settings = saved


    m_none = offered(cfgd("[auth]\nmode = 'off'\n"), Auth({}))
    check("route: a board with no verify key registers nothing", m_none.routes == {}, m_none.routes)
    m_id = offered(cfgd('[behind_frontdoor]\nidentity_secret_file = "/k"\n'), Auth({}))
    check("route: a board that checks identities but names no verify key registers nothing", m_id.routes == {}, m_id.routes)
    auth = Auth(TABLE_OF_TOKENS)
    m = offered(CFG, auth)
    check("route: a board with the key registers GET /frontdoor/verify, and only that", list(m.routes) == [("/frontdoor/verify", ("GET",))], list(m.routes))

    # `dset.settings`/`check_verify` read the running config: point them at the made-up table for the calls
    saved_settings, saved_check = dset.settings, door.check_verify
    dset.settings = lambda cfg=None: saved_settings(CFG)
    door.check_verify = lambda value, cfg=None, now=None: saved_check(value, CFG, now)
    try:
        H = lambda tok="good-google", signed=True, extra=None: {**({HEADER: sign()} if signed else {}), **({"Authorization": f"Bearer {tok}"} if tok is not None else {}), **(extra or {})}
        st, body, hd = call(m, H())
        check("route: a good token is 200 with the address in lower case, who signed in by Google, and nothing else", st == 200 and json.loads(body) == {"email": "alice@example.test", "via": "google"}, (st, body))
        check("route: the answer is no-store and holds no token", hd.get("cache-control") == "no-store" and "good-google" not in body, (hd, body))
        st, body, _ = call(m, H("good-portal"))
        check("route: the portal's machine token says via portal", st == 200 and json.loads(body) == {"email": "owner@example.test", "via": "portal"}, (st, body))
        st, body, hd = call(m, H("nope"))
        check("route: an unknown token is 401 invalid_token, no-store", st == 401 and json.loads(body) == {"error": "invalid_token"} and hd.get("cache-control") == "no-store", (st, body, hd))
        for label, hdrs in (("no Authorization header", H(None)), ("an empty bearer", H("")), ("a Basic header", H(None, extra={"Authorization": "Basic Zm9vOmJhcg=="}))):
            n0 = len(auth.calls)
            st, body, _ = call(m, hdrs)
            check(f"route: {label} is 401 invalid_token and the route does not ask the library", st == 401 and json.loads(body) == {"error": "invalid_token"} and len(auth.calls) == n0, (st, body))
        for tok in ("no-address", "empty-address"):
            st, body, _ = call(m, H(tok))
            check(f"route: a token the library accepts but names no address ({tok}) is 401", st == 401 and json.loads(body) == {"error": "invalid_token"}, (st, body))
        st, body, hd = call(m, H("boom"))
        check("route: a check that raises is 503 unavailable, never 401, and says nothing of why", st == 503 and json.loads(body) == {"error": "unavailable"} and "secret.example" not in body and hd.get("cache-control") == "no-store", (st, body))
        n0 = len(auth.calls)
        for label, hdrs in (("no signed header", H(signed=False)), ("another secret", H(extra={HEADER: sign(OTHER)})), ("an old one", H(extra={HEADER: sign(now=__import__("time").time() - 400)})), ("a blank one", H(extra={HEADER: " "}))):
            st, body, hd = call(m, hdrs)
            check(f"route: {label} is 403 with a sentence whatever the bearer is, and the route does not ask the library", st == 403 and body.startswith("refused: ") and "good-google" not in body and hd.get("cache-control") == "no-store", (st, body))
        check("route: the route asked the library about no refused request", len(auth.calls) == n0, auth.calls[n0:])

        # the bearer is read as the MCP library's own middleware reads it for /mcp
        class Seen:
            def __init__(self): self.got = []
            async def verify_token(self, token):
                self.got.append(token); return None

        def middleware_reads(value):
            seen = Seen()
            scope = {"type": "http", "headers": [(b"authorization", value.encode("latin-1"))]}
            asyncio.run(BearerAuthBackend(seen).authenticate(HTTPConnection(scope)))
            return seen.got[0] if seen.got else ""

        for value in ("Bearer good-google", "bearer good-google", "BEARER good-google", "Bearer  good-google", "Bearer good-google ", " Bearer good-google", "Bearer\tgood-google", "Bearergood-google",
                      "Bearer good-google extra", "Bearer caf" + chr(233), "Basic Zm9vOmJhcg==", "Token good-google", "Bearer ", "Bearer", ""):
            n0 = len(auth.calls)
            st, body, _ = call(m, H(None, extra={"Authorization": value}))
            mine, theirs = auth.calls[n0:], middleware_reads(value)
            check(f"bearer: {value!r}: the route asks about exactly what the middleware reads (nothing for an empty one)", mine == ([theirs] if theirs else []), (mine, theirs))
            check(f"bearer: {value!r} is {'200' if theirs == 'good-google' else '401'}", st == (200 if theirs == "good-google" else 401), (st, body))
        st, body, _ = call(m, H(None, extra={"Authorization": "Bearer  good-google"}))
        check("bearer: two spaces before a good token is 401, as /mcp refuses it", st == 401 and json.loads(body) == {"error": "invalid_token"}, (st, body))
        # the challenge of a 401 is the app's own guard's (the real library class on a made-up app; the real board's is checked by the board scenario)
        guarded = RequireAuthMiddleware(None, ["s1"], AnyHttpUrl("https://board.example.test/.well-known/oauth-protected-resource/mcp"), ["s1"])
        app = Starlette(routes=[Route("/healthz", lambda r: None), Route("/mcp", endpoint=guarded, methods=["POST"])])
        meta = 'scope="s1", resource_metadata="https://board.example.test/.well-known/oauth-protected-resource/mcp"'
        no_sign_in = offered(CFG, None)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            st, body, hd = call(m, H(None), app=app)
            check("challenge: no Authorization header is 401, the same body, and the guard's challenge with no error", st == 401 and json.loads(body) == {"error": "invalid_token"} and hd.get("www-authenticate") == f"Bearer {meta}", (st, body, hd))
            for tok in ("nope", "no-address", ""):
                st, body, hd = call(m, H(tok), app=app)
                got = hd.get("www-authenticate", "")
                check(f"challenge: a bearer that is not accepted ({tok!r}) is 401 with the guard's invalid_token challenge", st == 401 and got.startswith('Bearer error="invalid_token", error_description="') and got.endswith(meta) and hd.get("cache-control") == "no-store", (st, hd))
            for label, want, got_ in (("200", 200, call(m, H(), app=app)), ("403", 403, call(m, H(signed=False), app=app)), ("503", 503, call(m, H("boom"), app=app)), ("404", 404, call(no_sign_in, H(), app=app))):
                check(f"challenge: {label} carries no WWW-Authenticate", got_[0] == want and "www-authenticate" not in got_[2], got_)
        check("challenge: nothing was said of a missing challenge", "WWW-Authenticate" not in err.getvalue(), err.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            st, body, hd = call(m, H(None), app=Starlette(routes=[]))
        check("challenge: an app with no guarded route answers 401 without the header, and says so", st == 401 and "www-authenticate" not in hd and "no WWW-Authenticate for a 401" in err.getvalue(), (st, hd, err.getvalue()))

        secret_file("identity-same.key", SECRET)
        dset.settings = lambda cfg=None: saved_settings(both(SAME))
        dlog._told.clear(); n0 = len(auth.calls)
        with contextlib.redirect_stderr(io.StringIO()):
            st, body, hd = call(m, H())
        check("route: a verify secret that is the identity secret is 403 with the sentence, no-store, and the route does not ask the library",
              st == 403 and body == door.SAME_SECRET and hd.get("cache-control") == "no-store" and len(auth.calls) == n0, (st, body, auth.calls[n0:]))
        dset.settings = lambda cfg=None: saved_settings(CFG)
        m_noauth = offered(CFG, None)
        m_noauth.auth = None
        st, body, _ = call(m_noauth, H())
        check("route: a board with no auth object answers a signed request 404, and says nothing of tokens", st == 404 and "token" not in body, (st, body))
        st, body, _ = call(m_noauth, H(signed=False))
        check("route: ...and an unsigned one 403 first", st == 403, (st, body))
    finally:
        dset.settings, door.check_verify = saved_settings, saved_check

    if fails:
        print(f"\n{len(fails)} failures in {len(ran)} checks"); sys.exit(1)
    print(f"ok: front door verify route scenario, {len(ran)} checks")


_parts.main(__file__, "frontdoor_checks", [("frontdoor_members", part_frontdoor_members, []), ("frontdoor_signin_boards", part_frontdoor_signin_boards, []), ("frontdoor_verify", part_frontdoor_verify, [])])
