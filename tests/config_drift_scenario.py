"""Scenario test for the report-only config drift check (stackshot/audit/config_drift.py), over a fixture base and two board files in a temporary folder.

Covers: the exact finding lines (a key a board sets to the base's value; a key two files hold with different values); a key that matches a `[config_layering] per_board` pattern is not
listed; a board whose file cannot be read is named and the rest is still checked; a registry-skipped board is named; no value text is in any line (a secret-looking value is
planted in each file); with no board including a base the answer is empty; the audit's Env.config_drift hands the lines on and never raises.

    tests/run-suite config_drift  -> exit 0 / 1"""
import os, sys, pathlib
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(SCR)); sys.path.insert(0, SCR)
import _scratch
from stackshot.audit import config_drift as D
from stackshot.audit import audit_run

fails = []; n = [0]
def check(name, cond, got=None):
    n[0] += 1
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

H = D.HEAD
T = pathlib.Path(_scratch.mkdtemp(prefix="configdrift-"))
try:
    base = T / "base.toml"
    base.write_text('[config_layering]\nper_board = ["paths.*", "board.kind", "instance.*"]\n\n[board]\nname_exempt = ["alpha-agent"]\nkind = "shared"\n\n[paths]\nstore = "/base-secret-store"\n\n'
                    '[audit]\nat = "05:00"\nlane = "base-lane-token"\n\n[portal]\nurl = "https://base.example/portal-token"\n', encoding="utf-8")
    one = T / "one.toml"
    one.write_text('include = "base.toml"\n\n[board]\nname_exempt = ["alpha-agent"]\nkind = "personal"\n\n[paths]\nstore = "/one-secret-store"\n\n[audit]\nat = "05:00"\nlane = "one-lane-token"\n\n'
                   '[instance]\nmachine = "one-machine-token"\n', encoding="utf-8")
    two = T / "two.toml"
    two.write_text('include = "base.toml"\n\n[paths]\nstore = "/two-secret-store"\n\n[audit]\nlane = "two-lane-token"\n\n[instance]\nmachine = "two-machine-token"\n\n[portal]\nurl = "https://two.example/portal-token"\n', encoding="utf-8")
    bad = T / "bad.toml"
    bad.write_text("this is [not toml\n", encoding="utf-8")

    got = D.lines_of([("one", one), ("two", two)])
    want = [
        f"{H}: board one sets audit.at to the base's own value; the board file can leave it out",
        f"{H}: board one sets board.name_exempt to the base's own value; the board file can leave it out",
        f"{H}: audit.lane differs between base base.toml, board one, board two and is on no per_board pattern",
        f"{H}: portal.url differs between base base.toml, board two and is on no per_board pattern",
    ]
    check("exact lines", got == want, got)
    check("per_board keys are not listed", not any(k in ln for ln in got for k in ("paths.store", "board.kind", "instance.machine")), got)
    check("no value text", not any(tok in ln for ln in got for tok in ("secret", "token", "05:00", "example", "personal", "alpha-agent")), got)

    got = D.lines_of([("one", one), ("bad", bad), ("two", two)], ["gone"])
    check("unreadable board is named, the rest is checked", got[-2:] == [f"{H}: board bad (TOMLDecodeError) not read", f"{H}: board gone not read"] and got[:-2] == want, got)
    check("no value text in the unreadable lines", not any("not toml" in ln for ln in got), got)

    gone = T / "gone.toml"
    check("a missing file is named", D.lines_of([("one", one), ("gone", gone)])[-1] == f"{H}: board gone (FileNotFoundError) not read")

    noinc = T / "noinc.toml"
    noinc.write_text('[paths]\nstore = "/x"\n', encoding="utf-8")
    check("one board, no include: nothing", D.lines_of([("main", noinc)]) == [])
    check("no include anywhere: nothing, even with an unreadable board", D.lines_of([("main", noinc), ("bad", bad)], ["gone"]) == [])
    check("a shared file of two boards is one file", D.lines_of([("one", one), ("one-again", one)]) == D.lines_of([("one", one)]))

    nolist = T / "nolist.toml"
    nolist.write_text('[config_layering]\nper_board = "paths.*"\n[paths]\nstore = "/b"\n', encoding="utf-8")
    inc2 = T / "inc2.toml"
    inc2.write_text('include = "nolist.toml"\n[paths]\nstore = "/c"\n', encoding="utf-8")
    check("a per_board that is no list is no pattern", D.lines_of([("c", inc2)]) == [f"{H}: paths.store differs between base nolist.toml, board c and is on no per_board pattern"], D.lines_of([("c", inc2)]))

    # read() on the registry's boards, and the audit's hook
    from stackshot.core import boards as B
    class Bd:
        def __init__(s, name, config): s.name, s.config = name, config
    real = B.listing
    B.listing = lambda client_only=False: ([Bd("one", str(one)), Bd("two", str(two))], [("skipped-board", "why text")])
    try:
        r = D.read()
        check("read: checked, the lines, the skipped board", r["checked"] and r["lines"] == want + [f"{H}: board skipped-board not read"] and "why text" not in " ".join(r["lines"]), r)
        env = audit_run.Env()
        check("env hands the lines on", env.config_drift() == r)
        B.listing = lambda client_only=False: (_ for _ in ()).throw(RuntimeError("boom"))
        r = env.config_drift()
        check("a failing check is a check not made", r["checked"] is False and r["lines"] == [] and "RuntimeError" in r["note"], r)
        check("env.config_check replaces it", audit_run.Env(config_check=lambda: {"checked": True, "note": "", "lines": ["x"]}).config_drift()["lines"] == ["x"])
    finally:
        B.listing = real
finally:
    pass      # _scratch removes the folder when the suite ends

print(("FAIL " + ", ".join(fails)) if fails else f"ok config_drift ({n[0]} checks)"); sys.exit(1 if fails else 0)
