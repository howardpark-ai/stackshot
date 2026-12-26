"""Scenario tests for the Machines panel and the boxes it draws, in three parts that each run in a process of their own: the machine cards, a retired box that has no card, and a new board that lists no machine it has not got.

Part `machines` - the Machines panel's machine cards — fixture data, no live store, no network, no server.

Covers: one card per fleet machine with its name as the bold first label (box-a, box-c, box-b, box-e), the package rows inside it with their state words (latest ✓, update <version>,
offline); versions.json with no ssh read (a configured ssh host has no card); an alert card (a failed setup step) as a failure line inside its machine's card.
Also: the publisher found from the hostname (the names table, the fleet state, the hostname itself; an explicit [fleet] publisher_letter wins; fails open to a).

Part `retired_box` - a retired box: its letter is in [fleet] retired_letters, so it has no card — fixture data, no live store, no network, no server.

Covers: the Machines panel, `fleet.names()`, `fleet.machines_order()`, the versions read (`machines_state`, versions.json), the board's per-machine facts (so a failed setup on a retired box gives
no alert card) and the sessions tool's Machines list leave out the letters in [fleet] retired_letters (`fleet.drawn_letters`), also a retired letter that has a row in the names table, while
`fleet.letters()` and the readers that find a session or an owner (`fleet.sessions()`, `by_name`) still see every folder; the default (no key, an empty list) draws every folder's letter; the key's
shapes (one string, spaces around a letter, items that are not strings, a value that is not a list, a letter in another case) never raise and retire only what is named; the publisher's letter is
never left out; a change of the setting is read at the next draw. The server side is untouched: `clients.checkin` and `clients.tick` still write a retired box's folder and keep its sessions as
last known (a session gone from the box is marked gone there), and a successor of the same name on another box resolves to the running one.

Part `new_board` - the publisher of a new board has no name and nothing to show, so no panel card and no board.md entry; a package row, a failed setup step or a hostname keeps it; a named fleet is drawn as before.

The parts set up different instances, and each part changes module state of the code under test that the other would meet, so each part runs in a process of its own;
the file runs them one after the other, adds their check counts and exits 1 when a part fails.

    tests/run-suite machines        -> exit 0 / 1"""
import os, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
PARTS = ("machines", "retired_box", "new_board")


# ================================================================ part machines: the Machines panel's machine cards
def part_machines():
    import json, os, re, sys, pathlib, tempfile, logging, subprocess, datetime, shutil
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="machinestest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("fleet_names", f"{tmp}/names.tsv")):   # names.tsv: absent until the publisher section below writes it
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^latest_lookups = true', 'latest_lookups = false', toml); assert n == 1                  # never npm or GitHub
    toml += '\n[[machines_panel.packages]]\nname = "gbrain"\nowner = ""\ninstalled = "cmd:~/.bun/bin/gbrain --version"\nmachines = ["a"]\nlatest = "github-release:x/y"\n'
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    for d in ("store/a", "fleet/a", "fleet/b", "fleet/d", "fleet/x", "state/site", "state/anchor-hub", "secrets", "touch"): (T / d).mkdir(parents=True)
    for L, nm, cv in (("a", "box-a", "1.7.40"), ("b", "box-c", "1.7.30"), ("d", "box-b", "1.7.40"), ("x", "box-e", "1.7.40")):
        m = {"letter": L, "fleet": nm, "claude": cv}
        if L != "a": m["online"] = {"ok": L != "x", "since": "2026-10-20T00:00:00Z"}       # x: a puller that stopped checking in
        (T / f"fleet/{L}/machine.json").write_text(json.dumps(m)); (T / f"fleet/{L}/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "state/site/versions.latest.json").write_text(json.dumps({"claude code": "1.7.40", "gbrain": "1.9.12"}))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"))
        if not cond: fails.append(name)

    from stackshot.fleet import versions as ver
    from stackshot.web.ui import render as ui_render
    ver._installed_cmd = lambda cmd: "1.9.12" if "gbrain" in cmd else "1.7.40"      # this box's own copies, not run here

    def panel():
        h = ui_render.Board(str(T / "store")).render({"html"})["html"]
        sec = h[h.find('<section id="machines">'):]; return sec[:sec.find("</details>")]      # the fold's body: the drag grip after it carries a title of its own
    def ncards(sec): return len(re.findall(r'<div class="pc mach[" ]', sec))      # a card with a failure line carries the alert border: "pc mach bad"
    def names(sec): return re.findall(r'<b class="lbl mh">([^<]*)</b>', sec)
    def card(sec, name):
        cols = sec.split('<div class="mcol">')[1:]
        return next((c for c in cols if f'">{name}</b>' in c.split("</b>")[0] + "</b>"), "")
    def rows(c):
        return re.findall(r'<div class="mr (\w+)"><(?:span|a)[^>]*>([^<]*)</(?:span|a)><span class="val">([^<]*)</span><span class="st[^"]*">([^<]*)</span></div>', c)


    # ---- the fleet's four cards; the config still lists two ssh hosts, which nothing reads or draws any more
    doc = ver.write(force=True)
    check("versions.json has no ssh_hosts key and the ssh read is gone", "ssh_hosts" not in doc and not hasattr(ver, "ssh_hosts_read") and not hasattr(ver, "_ssh") and not ver.OUT.parent.joinpath("versions.ssh.json").exists(), sorted(doc))
    sec = panel()
    check("four cards, the machine's name the bold first label inside each: the fleet's only (a configured ssh host has none)",
          names(sec) == ["box-a", "box-c", "box-b", "box-e"] and ncards(sec) == 4, names(sec))
    check("a card is its name, then its rows: no heading outside it", '<div class="mh"' not in sec and re.search(r'<div class="mcol"><div class="pc mach"><b class="lbl mh">box-a</b>', sec) is not None, sec[:600])
    a, b, x = (card(sec, n) for n in ("box-a", "box-c", "box-e"))
    check("fleet card: box-a has claude code and gbrain, both latest ✓",
          [(r[0], r[1], r[2], r[3]) for r in rows(a)] == [("latest", "claude code", "1.7.40", "latest ✓"), ("latest", "gbrain", "1.9.12", "latest ✓")], rows(a))
    check("fleet card: a machine behind shows → <latest> (no word update); one whose puller stopped shows offline",
          [(r[0], r[3]) for r in rows(b)] == [("update", "→ 1.7.40")] and [(r[0], r[3]) for r in rows(x)] == [("offline", "offline")], (rows(b), rows(x)))
    check("update word: '→ <latest>', and no arrow at all while the latest version is empty, unknown or blank",
          ui_render._update_word("1.7.40") == "→ 1.7.40" and all(ui_render._update_word(x) == "" for x in ("", None, "?", "  ")), [ui_render._update_word(x) for x in ("1.7.40", "", None, "?")])
    check("machine cards carry no hover text: no title attribute on any card, name or row",
          ncards(sec) == 4 and all("title=" not in c for c in sec.split('<div class="mcol">')[1:]), sec[:600])

    # ---- gbrain per machine: `installed = "fleet"` with `fact = "gbrain"` reads the machine.json key of that name; a machine without it has no gbrain row
    pkgs = ver._cfg.CFG["machines_panel"]["packages"]; old_gb = next(p for p in pkgs if p["name"] == "gbrain"); host_only = dict(old_gb)
    old_gb.clear(); old_gb.update({"name": "gbrain", "owner": "", "installed": "fleet", "fact": "gbrain", "self_cmd": "~/.bun/bin/gbrain --version", "latest": "github-release:x/y"})
    for L, v in (("b", "1.9.0"), ("x", "1.9.12")):          # box-c and box-e report gbrain; box-a (the publisher) reads its own binary; box-b reports none
        m = json.loads((T / f"fleet/{L}/machine.json").read_text()); m["gbrain"] = v; (T / f"fleet/{L}/machine.json").write_text(json.dumps(m))
    ver.write(force=True); sec = panel()
    gb = {n: [r for r in rows(card(sec, n)) if r[1] == "gbrain"] for n in ("box-a", "box-c", "box-b", "box-e")}
    check("gbrain per machine: a machine that reports it shows its own version (behind shows the arrow), the publisher its own binary's, an offline one offline",
          [(r[0], r[2], r[3]) for r in gb["box-a"]] == [("latest", "1.9.12", "latest ✓")] and [(r[0], r[2], r[3]) for r in gb["box-c"]] == [("update", "1.9.0", "→ 1.9.12")]
          and len(gb["box-e"]) == 1 and gb["box-e"][0][0] == "offline", gb)
    check("gbrain per machine: a machine that reports no gbrain has no gbrain row (its claude row stays)", gb["box-b"] == [] and len(rows(card(sec, "box-b"))) == 1, rows(card(sec, "box-b")))
    check("gbrain per machine: the claude row reads claude, not the gbrain key", [r[2] for r in rows(card(sec, "box-c")) if r[1] == "claude code"] == ["1.7.30"], rows(card(sec, "box-c")))
    old_gb.clear(); old_gb.update(host_only)                # the host-only form (cmd: and machines = [..]) is unchanged: box-c's own gbrain key is not read
    ver.write(force=True); sec = panel()
    check("gbrain host-only form: a `cmd:` package still shows on the publisher only, whatever other machines report",
          [r[1] for r in rows(card(sec, "box-a"))] == ["claude code", "gbrain"] and all(r[1] != "gbrain" for n in ("box-c", "box-b", "box-e") for r in rows(card(sec, n))), [rows(card(sec, n)) for n in ("box-a", "box-c")])

    # ---- the puller's gbrain fact and the server keeping it
    import stat, time as _time
    from stackshot.fleet import puller as pl, clients as cl
    bin_ = T / "gbbin"; bin_.mkdir(); home_ = T / "home"; (home_ / ".bun/bin").mkdir(parents=True)
    saved = (os.environ.get("PATH"), os.environ.get("HOME"))
    os.environ["PATH"] = str(bin_); os.environ["HOME"] = str(home_)
    def fake(path, body):
        path.write_text("#!/bin/sh\n" + body + "\n"); path.chmod(path.stat().st_mode | stat.S_IXUSR)
    def ask():
        pl._GB["at"] = 0.0; return pl.gbrain_version()
    try:
        check("puller gbrain fact: no gbrain on the box is an empty answer, no error", ask() == "")
        fake(home_ / ".bun/bin/gbrain", 'echo "gbrain 1.9.12"')
        check("puller gbrain fact: found at ~/.bun/bin, the first version-shaped token", ask() == "1.9.12", ask())
        fake(bin_ / "gbrain", 'echo "v2.0.1"')
        check("puller gbrain fact: found on PATH first, a leading v dropped", ask() == "2.0.1", ask())
        fake(bin_ / "gbrain", "exit 3")
        check("puller gbrain fact: a binary that prints no version is skipped (the next candidate answers)", ask() == "1.9.12", ask())
        fake(home_ / ".bun/bin/gbrain", "exit 3")
        check("puller gbrain fact: …and none answering is an empty answer", ask() == "")
        fake(bin_ / "gbrain", 'echo 5.5.5'); pl._GB["at"] = _time.time()
        check("puller gbrain fact: the answer is kept for ten minutes (no process per poll)", pl.gbrain_version() == "", pl.gbrain_version())
    finally:
        for k, v in zip(("PATH", "HOME"), saved):
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    view_was = cl.VIEW; cl.VIEW = T / "view"                               # a view folder of its own: the server prunes the machines it does not know
    NOW_ = _time.time(); (T / "names.tsv").write_text("box-a-os\tbox-a\ta\n", encoding="utf-8")     # the names table maps the check-in's host to letter a (removed again below)
    cl.checkin("box-a-os", [], {"claude": "1.7.40", "gbrain": "1.9.12"}, now=NOW_)
    mj = lambda: (cl.tick(NOW_ + 70), json.loads((T / "view/a/machine.json").read_text()))[1]
    check("server: a check-in's gbrain fact is kept on the machine and written into machine.json", mj().get("gbrain") == "1.9.12", mj())
    cl.checkin("box-a-os", [], {"claude": "1.7.40"}, now=NOW_ + 30)
    check("server: a check-in with no gbrain key leaves the last one", mj().get("gbrain") == "1.9.12", mj())
    cl.checkin("box-a-os", [], {"claude": "1.7.40", "gbrain": ""}, now=NOW_ + 60)
    check("server: an empty gbrain fact (removed from the box) drops the version", "gbrain" not in mj(), mj())
    (T / "names.tsv").unlink(); cl.VIEW = view_was

    # ---- an alert card stays outside the machine's card
    m = json.loads((T / "fleet/b/machine.json").read_text())
    m["setup"] = {"at": "2026-10-15T00:00:00Z", "ok": False, "step": "Install Claude Code", "reason": "winget exited"}; (T / "fleet/b/machine.json").write_text(json.dumps(m))
    sec = panel(); b = card(sec, "box-c")
    check("alert: a failed setup step is a failure line at the foot of the machine's card (the alert border, the reason in its hover text), not a version row",
          ncards(sec) == 4 and b.startswith('<div class="pc mach bad">') and b.count('<div class="mf"') == 1 and b.index('<div class="mf"') > b.rindex('<div class="mr ') and "setup failed ✗" in b and "Install Claude Code" in b
          and 'title="setup failed at step Install Claude Code' in b and "winget exited" in b and len(rows(b)) == 1, b)



    # ---- the publisher is the box the server runs on, found from the hostname; its own card is live
    from stackshot.fleet import fleet as flt
    FL = ver._cfg.CFG.setdefault("fleet", {}); NAMES = T / "names.tsv"
    own_was = flt.own_hostname
    check("publisher: the key is unset in the example config, so what follows finds the box from its hostname", not FL.get("publisher_letter"), FL)
    flt.own_hostname = lambda: "Host-Z.example.net"
    check("publisher: no readable names table and no fleet machine of that name: the key every install had before, a", flt.publisher() == "a", flt.publisher())
    NAMES.write_text("# os hostname\tfleet name\tletter\nbox-a\tbox-a\ta\nHOST-Z\tbox-z\tz\n", encoding="utf-8")
    check("publisher: unset, the names table's row for this box gives its letter (OS hostname, any case, domain left off)", flt.publisher() == "z", flt.publisher())
    flt.own_hostname = lambda: "box-z"
    check("publisher: …or by the fleet name in that row", flt.publisher() == "z", flt.publisher())
    FL["publisher_letter"] = "b"
    check("publisher: an explicit [fleet] publisher_letter wins over the hostname", flt.publisher() == "b", flt.publisher())
    FL["publisher_letter"] = "  "
    check("publisher: a blank value is unset", flt.publisher() == "z", flt.publisher()); FL.pop("publisher_letter")
    flt.own_hostname = lambda: "stranger"
    check("publisher: a hostname the table does not list and no fleet machine answers to is its own key (lower-cased), not another box's letter", flt.publisher() == "stranger", flt.publisher())
    (T / "fleet/q").mkdir(); (T / "fleet/q/machine.json").write_text(json.dumps({"letter": "q", "fleet": "Stranger", "claude": "1.7.40"})); (T / "fleet/q/sessions.json").write_text("{}")
    check("publisher: …unless the fleet state holds a machine of that name: its letter", flt.publisher() == "q", flt.publisher())
    shutil.rmtree(T / "fleet/q")
    flt.own_hostname = lambda: ""
    check("publisher: a hostname that cannot be read fails open to a", flt.publisher() == "a", flt.publisher())
    flt.own_hostname = lambda: "box-z"; NAMES.write_text("not\ta\ttable", encoding="utf-8")
    check("publisher: a readable names table with no row of this box gives the hostname key", flt.publisher() == "box-z", flt.publisher())
    NAMES.unlink()
    check("publisher: a names table that cannot be read gives a", flt.publisher() == "a", flt.publisher())
    NAMES.write_text("HOST-Z\tbox-z\tz\n", encoding="utf-8")
    check("own host: the OS hostname and the names table's hostname and fleet name are this box; another name is not",
          flt.is_own_host("box-z") and flt.is_own_host("HOST-Z") and flt.is_own_host("host-z.example.net") and not flt.is_own_host("box-d") and not flt.is_own_host(""), flt.own_names())
    check("panel order: the publisher's name first, then the fleet by letter",
          flt.machines_order({"a": "box-a", "z": "box-z", "b": "box-c"}) == ["box-z", "box-a", "box-c"], flt.machines_order({"a": "box-a", "z": "box-z", "b": "box-c"}))
    # ---- a names row with the letter "-" or the status "retired" is no machine: no letter, no card, no name for this box
    from stackshot.fleet import clients as _cl
    NAMES.write_text("# hostname\tfleet name\tletter\tstatus\ttags\n"
                     "host-n\tdesk-n\tn\n"                           # three columns: as before
                     "host-k\tdesk-k\tk\tactive\tlaptop,mac\n"       # five columns, active
                     "host-m\tdesk-m\ts\t\n"                         # an empty status
                     "host-x\tdesk-x\t-\tactive\n"                   # no board letter
                     "host-y\tdesk-y\t-\tactive\n"                   # a second one: it must not collide with the first
                     "host-r\tdesk-r\tr\tretired\tspare\n", encoding="utf-8")
    got_names = {L: n for L, n in flt.names().items() if L in ("n", "k", "s", "-", "r")}
    check("names table: a row with letter - or status retired is left out of names(); the other rows stay", got_names == {"n": "desk-n", "k": "desk-k", "s": "desk-m"}, got_names)
    rows = flt._names_rows()
    check("names table: _names_rows() skips the - and retired rows", rows == [("host-n", "desk-n", "n"), ("host-k", "desk-k", "k"), ("host-m", "desk-m", "s")], rows)
    tbl = _cl.names_table()
    check("names table: names_table() skips the - and retired rows",
          set(tbl) == {"host-n", "desk-n", "host-k", "desk-k", "host-m", "desk-m"} and tbl["host-k"] == ("desk-k", "k"), tbl)
    flt.own_hostname = lambda: "host-x"
    check("names table: a - row does not make its host this box", not flt.is_own_host("desk-x") and flt.own_names() == {"host-x"}, flt.own_names())
    flt.own_hostname = own_was; NAMES.unlink(missing_ok=True)
    return ran, fails


# ================================================================ part retired_box: a retired box has no card
def part_retired_box():
    import json, os, re, sys, pathlib, logging, shutil
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="retiredboxtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("fleet_names", f"{tmp}/names.tsv")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^latest_lookups = true', 'latest_lookups = false', toml); assert n == 1                  # never npm or GitHub
    toml += '\n[[machines_panel.packages]]\nname = "claude code"\nowner = ""\ninstalled = "fleet"\nlatest = "github-release:x/y"\n'
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    FLEET = T / "state/clients/fleet"                                    # the one folder the server writes and the readers read
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(FLEET))
    for d in ("store/a", "state/site", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "state/site/versions.latest.json").write_text(json.dumps({"claude code": "1.7.40"}))
    NAMES = T / "names.tsv"
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"))
        if not cond: fails.append(name)

    from stackshot.fleet import fleet as flt
    from stackshot.fleet import clients
    from stackshot.fleet import versions as ver
    from stackshot.web.ui import render as ui_render
    from stackshot.web import render as txt_render
    from stackshot.web.tools import sessions as sess_tool
    from stackshot.service import fleet_events
    ver._installed_cmd = lambda cmd: "1.7.40"
    flt.publisher = lambda: "a"                                          # the box the server runs on: this test's own, whatever the host is called
    sess_tool._fleet_names = fleet_events.fleet_names                     # what register() hands the tool
    FL = flt._cfg.CFG.setdefault("fleet", {})
    def retire(v):
        if v is None: FL.pop("retired_letters", None)
        else: FL["retired_letters"] = v

    NOW = 1_800_000_000.0
    def put(L, fleet_name, **extra):
        """A machine's folder as the view writes it (machine.json and sessions.json), for the reader checks."""
        (FLEET / L).mkdir(parents=True, exist_ok=True)
        (FLEET / L / "machine.json").write_text(json.dumps({"letter": L, "fleet": fleet_name, "claude": "1.7.40", "online": {"ok": True, "since": "2026-10-20T00:00:00Z"}, **extra}))
        (FLEET / L / "sessions.json").write_text(json.dumps({f"0000000{L}-0000-0000-0000-000000000000": {"name": f"sess-{L}", "seen": "2026-10-20T00:00:00Z", "machine": L, "url": ""}}))
    def panel():
        h = ui_render.Board(str(T / "store")).render({"html"})["html"]
        sec = h[h.find('<section id="machines">'):]; return sec[:sec.find("</details>")]
    def cards(sec): return re.findall(r'<b class="lbl mh">([^<]*)</b>', sec)

    # ---- 1. the readers
    for L, nm in (("a", "box-a"), ("b", "box-b"), ("e", "box-e")): put(L, nm)
    m = json.loads((FLEET / "e/machine.json").read_text()); m["setup"] = {"at": "2026-10-15T00:00:00Z", "ok": False, "step": "Install Claude Code", "reason": "winget exited"}
    (FLEET / "e/machine.json").write_text(json.dumps(m))                 # the retired box's old failure: it must not come back as an alert card
    ver.write(force=True)
    check("default (no key): every folder is drawn, the failed box's alert on its card", cards(panel()) == ["box-a", "box-b", "box-e"] and flt.drawn_letters() == ["a", "b", "e"], cards(panel()))
    retire([])
    check("an empty list retires nothing", flt.drawn_letters() == ["a", "b", "e"] and flt.retired_letters() == frozenset())

    retire(["e"])
    ver.write(force=True); sec = panel()
    check("a retired box has no card, though its folder is there", cards(sec) == ["box-a", "box-b"] and "box-e" not in sec and "Install Claude Code" not in sec, cards(sec))
    check("fleet.names(): the retired box's folder names nothing", flt.names() == {"a": "box-a", "b": "box-b"}, flt.names())
    check("fleet.machines_order(): the retired box is not in the order", flt.machines_order() == ["box-a", "box-b"], flt.machines_order())
    check("fleet.drawn_letters() leaves the retired letter out; fleet.letters() still lists the folder", flt.drawn_letters() == ["a", "b"] and flt.letters() == ["a", "b", "e"], (flt.drawn_letters(), flt.letters()))
    ms, st = ver.machines_state()
    check("the versions read gives the retired box no version and no state", sorted(ms) == ["a", "b"] and sorted(st) == ["a", "b"], (ms, st))
    doc = json.loads((T / "state/site/versions.json").read_text()); pk = next(p for p in doc["packages"] if isinstance(p.get("machines"), dict))
    check("versions.json carries no machine for the retired box", sorted(pk["machines"]) == ["a", "b"] and sorted(pk["machine_state"]) == ["a", "b"], pk)
    check("the board's per-machine facts leave the retired box out (no alert card)", sorted(ui_render.Board(str(T / "store")).mfacts) == ["a", "b"] and sorted(txt_render.Board(str(T / "store")).mfacts) == ["a", "b"])
    listing = sess_tool._sessions_listing("").split("Sessions (")[0]               # the Machines lines (a session of the retired box is still listed under Sessions: its identity is kept)
    check("the sessions tool lists the drawn machines only", "- box-a:" in listing and "- box-b:" in listing and "box-e" not in listing, listing)
    check("what finds sessions still reads every folder: the retired box's session is in fleet.sessions() and its name resolves",
          "0000000e-0000-0000-0000-000000000000" in flt.sessions() and flt.by_name().get("sess-e") == "0000000e-0000-0000-0000-000000000000", sorted(flt.sessions()))

    NAMES.write_text("box-a-os\tbox-a\ta\nbox-b-os\tbox-b\tb\nbox-e-os\tbox-e\te\nbox-q-os\tbox-q\tq\n", encoding="utf-8")      # the retired boxes still have their rows in the names table (q has no folder)
    check("a retired letter that has a row in the names table is not named either (with a folder, or with none)", flt.names() == {"a": "box-a", "b": "box-b", "q": "box-q"} and cards(panel()) == ["box-a", "box-b", "box-q"], (flt.names(), cards(panel())))
    retire(["e", "q"])
    check("…a retired letter with a row and no folder", flt.names() == {"a": "box-a", "b": "box-b"} and cards(panel()) == ["box-a", "box-b"], (flt.names(), cards(panel())))
    retire(["e"]); NAMES.unlink()

    # ---- 2. the shapes of the key
    for label, v, want in (("one string", "e", ["a", "b"]), ("spaces around a letter", [" e "], ["a", "b"]), ("items that are not strings, an empty one", [1, None, "", "  ", "e", ["b"]], ["a", "b"]),
                           ("a value that is not a list", {"e": 1}, ["a", "b", "e"]), ("a number", 5, ["a", "b", "e"]), ("a letter in another case", ["E"], ["a", "b", "e"]),
                           ("two letters", ["b", "e"], ["a"]), ("a letter no folder has", ["z"], ["a", "b", "e"]), ("key absent", None, ["a", "b", "e"])):
        retire(v)
        try: got = flt.drawn_letters()
        except Exception as ex: got = repr(ex)
        check(f"the key as {label}: never raises, retires only what is named", got == want, got)
    retire(["b", "e"]); check("a change of the setting is read at the next draw", flt.drawn_letters() == ["a"] and flt.names() == {"a": "box-a"}, (flt.drawn_letters(), flt.names()))

    # ---- 3. the publisher is never left out
    retire(["a", "e"])
    check("a retired letter that is the publisher's own is still drawn", flt.drawn_letters() == ["a", "b"] and sorted(flt.names()) == ["a", "b"], (flt.drawn_letters(), flt.names()))
    flt.publisher = lambda: "e"
    check("…whichever letter the publisher is", flt.drawn_letters() == ["b", "e"], flt.drawn_letters())
    flt.publisher = lambda: "a"

    # ---- 4. the server writes a retired box's folder as before
    for L in ("a", "b", "e"): shutil.rmtree(FLEET / L)
    retire(["e"])
    SA, SB = "00000001-0000-4000-8000-000000000001", "00000002-0000-4000-8000-000000000002"
    NAMES.write_text("box-a-os\tbox-a\ta\nbox-b-os\tbox-b\tb\nbox-e-os\tbox-e\te\n", encoding="utf-8")
    clients.checkin("box-a-os", [], {"claude": "1.7.40"}, now=NOW)
    clients.checkin("box-e-os", [{"uuid": SA, "name": "twin"}], {"claude": "1.7.40"}, now=NOW)
    check("a retired letter's folder is written by a check-in", (FLEET / "e/machine.json").is_file() and SA in json.loads((FLEET / "e/sessions.json").read_text()), sorted(p.name for p in FLEET.iterdir()))
    clients.checkin("box-e-os", [], {"claude": "1.7.41"}, now=NOW + 30)
    row = json.loads((FLEET / "e/sessions.json").read_text())[SA]
    check("a session gone from the retired box is marked gone in its folder, not held as running", row.get("gone") and json.loads((FLEET / "e/machine.json").read_text())["claude"] == "1.7.41", row)
    clients.checkin("box-a-os", [{"uuid": SB, "name": "twin"}], {"claude": "1.7.40"}, now=NOW + 60)
    check("a successor of the same name on a drawn box resolves to the running session", flt.by_name().get("twin") == SB and not flt.running(flt.sessions()[SA]) and flt.running(flt.sessions()[SB]), flt.by_name())
    check("the retired box is still not drawn, though the server keeps writing it", flt.drawn_letters() == ["a"] and flt.letters() == ["a", "e"], (flt.drawn_letters(), flt.letters()))
    clients.tick(NOW + 90)
    check("the tick keeps writing it too", (FLEET / "e/machine.json").is_file())
    return ran, fails


# ================================================================ part new_board: a machine with no name and nothing to show is not listed
def part_new_board():
    import json, os, re, sys, pathlib, logging
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="newboardtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("fleet_names", f"{tmp}/names.tsv")):   # no names table
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^latest_lookups = true', 'latest_lookups = false', toml); assert n == 1                  # never npm or GitHub
    toml = re.sub(r'(?ms)^\[\[machines_panel\.packages\]\].*?(?=^\[|\Z)', '', toml); assert '[[machines_panel.packages]]' not in re.sub(r'(?m)^#.*$', '', toml)      # a hosted new member's config has no package row
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    for d in ("store/a", "fleet", "state/site", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"))
        if not cond: fails.append(name)

    from stackshot.fleet import fleet as flt
    from stackshot.fleet import versions as ver
    from stackshot.web.ui import render as ui_render
    from stackshot.web import render as txt_render
    ver._installed_cmd = lambda cmd: "1.9.12"

    def draw():
        """(the panel's Machines block, the home page, the panel as every other page draws it, the two board.md texts)"""
        ver.write(force=True)
        b = ui_render.Board(str(T / "store"))
        return (b.panel_blocks()["machines"], b.html(), b.panel_tail(),
                {"ui": b.markdown(), "published": txt_render.Board(str(T / "store")).markdown()})
    def head(md): m = re.search(r" · machines: (.*?) · rendered by ", md); return m.group(1) if m else None
    def table(md): return [l for l in md.split("## Machines\n", 1)[1].split("\n## ", 1)[0].split("\n") if l.startswith("|")] if "## Machines\n" in md else None
    def names(block): return re.findall(r'<b class="lbl mh">([^<]*)</b>', block)

    def nothing(label):
        block, home, tail, mds = draw()
        check(f"{label}: the panel has no Machines section, heading or card", block == "", block[:600])
        for where, h in (("the home page", home), ("the other pages' panel", tail)):
            check(f"{label}: {where} draws no machine card and no Machines section", 'class="pc mach' not in h and '<section id="machines">' not in h, re.findall(r'<section id="machines">.{0,300}', h, re.S))
        for where, md in mds.items():
            check(f"{label}: board.md ({where}) has no machines entry in its head line and no Machines section", head(md) is None and table(md) is None, (head(md), table(md)))

    check("the publisher of a new board is the placeholder key", flt.publisher() == "a", flt.publisher())
    nothing("a new board")
    (T / "fleet/a").mkdir(); (T / "fleet/a/machine.json").write_text('{"letter": "a"}'); (T / "fleet/a/sessions.json").write_text("{}")
    nothing("a new board whose unnamed machine has a state folder")

    # what else the section held stays when no machine is listed
    (T / "fleet/q").mkdir(); (T / "fleet/q/sessions.json").write_text("{}")
    (T / "fleet/q/machine.json").write_text(json.dumps({"letter": "q", "setup": {"ok": False, "step": "clone", "reason": "no network"}}))
    block = draw()[0]
    check("a failure of a machine with no card keeps its alert card, with no machine card beside it", 'class="pc alert bad"' in block and names(block) == [], block[:600])
    (T / "fleet/q/machine.json").unlink(); (T / "fleet/q/sessions.json").unlink(); (T / "fleet/q").rmdir()
    (T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "An item that waits for a recycle", "description": "- one", "status": "open", "metadata": {"recycle": True}}))
    block, _home, _tail, mds = draw()
    check("a waiting pane recycle keeps the panel's section for its line, with no card", 'id="recycle"' in block and 'class="matrix"' not in block, block[:600])
    for where, md in mds.items():
        check(f"…and board.md ({where}) keeps the line under the Machines heading, with no table", "## Machines\n\nPane recycle pending for " in md and table(md) == [], (head(md), table(md)))
    (T / "store/a/1.json").unlink()

    # something to show keeps the unnamed machine
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "setup": {"ok": False, "step": "clone", "reason": "no network"}}))
    block, _home, _tail, mds = draw()
    check("an unnamed machine with a failed setup step keeps its card", names(block) == ["a"] and 'class="mf"' in block, block[:600])
    for where, md in mds.items():
        check(f"…and its board.md ({where}) column and head entry, without the cloud's", head(md) == "a" and table(md)[0] == "| package | a |", (head(md), table(md)))
    (T / "fleet/a/machine.json").write_text('{"letter": "a"}')
    ver._cfg.CFG.setdefault("machines_panel", {})["packages"] = [{"name": "gbrain", "owner": "", "installed": "cmd:gbrain --version", "latest": "github-release:x/y"}]
    (T / "state/site/versions.latest.json").write_text(json.dumps({"gbrain": "1.9.12"}))
    block, _home, _tail, mds = draw()
    check("an unnamed machine with a package row keeps its card", names(block) == ["a"] and '<div class="mr latest">' in block, block[:600])
    for where, md in mds.items():
        check(f"…and its board.md ({where}) column", head(md) == "a" and table(md) == ["| package | a |", "|---|---|", "| gbrain | 1.9.12 (latest) |"], (head(md), table(md)))

    # a machine the hostname names (the publisher's key when the names table has no row of this box) is a name
    ver._cfg.CFG["machines_panel"]["packages"] = []
    own_was = flt.own_hostname; flt.own_hostname = lambda: "box-z"
    (T / "names.tsv").write_text("elsewhere\tbox-q\t-\n", encoding="utf-8")
    block, _home, _tail, mds = draw()
    check("a publisher keyed by its hostname is listed, though it has nothing to show", names(block) == ["box-z"], block[:600])
    flt.own_hostname = own_was; (T / "names.tsv").unlink()

    # a board with a named fleet and package rows is drawn as before, byte for byte
    ver._cfg.CFG["machines_panel"]["packages"] = [{"name": "gbrain", "owner": "", "installed": "cmd:gbrain --version", "latest": "github-release:x/y"}]
    (T / "fleet/a/machine.json").write_text('{"letter": "a", "fleet": "box-a"}')
    (T / "fleet/b").mkdir(); (T / "fleet/b/machine.json").write_text('{"letter": "b", "fleet": "box-b"}'); (T / "fleet/b/sessions.json").write_text("{}")
    block, _home, _tail, mds = draw()
    want = ('<div class="matrix"><div class="mcol"><div class="pc mach"><b class="lbl mh">box-a</b><div class="mr latest"><span class="lbl">gbrain</span><span class="val">1.9.12</span>'
            '<span class="st ok">latest \u2713</span></div></div></div><div class="mcol"><div class="pc mach"><b class="lbl mh">box-b</b></div></div></div>')
    check("named fleet: the panel's cards, byte for byte", want in block and block.startswith('<section id="machines">') and f'</summary>\n{want}</details>' in block, block)
    for where, md in mds.items():
        check(f"named fleet: board.md ({where}) head and table, byte for byte",
              f" \u00b7 machines: a \u00b7 b \u00b7 c \u00b7 rendered by stackshot_\n" in md and "## Machines\n\n| package | a | b |\n|---|---|---|\n| gbrain | 1.9.12 (latest) | \u2014 |\n\n" in md, (head(md), table(md)))
    return ran, fails


MARK = "@@machines part"
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--part":
        name = sys.argv[2]; assert name in PARTS, name
        ran, fails = {"machines": part_machines, "retired_box": part_retired_box, "new_board": part_new_board}[name]()
        print(f"{MARK} {name} {len(ran)} {len(fails)}"); sys.stdout.flush()
        sys.exit(0)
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
    print(f"ok: machines scenario, {total} checks")
