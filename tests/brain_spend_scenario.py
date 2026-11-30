"""Scenario test for the per-board brain spend cap (stackshot/core/brain_spend.py; docs/configuration-integrations.md, *Brain spend cap*). Offline: a fake spend log in a scratch folder,
a clock passed in, a fake gbrain runner. Nothing real is spent or paused.

Covers: 9.99 total runs and 10.00 stops; the day rolls over at midnight KST (23:59:59 and 00:00:00) and resumes; Claude and Voyage are counted apart and added for the cap; a missing log
stops rather than runs (and an unreadable or half-written one); an unreadable cap value is off, and off refuses the model steps; the enforcer pauses once, resumes only its own pause,
and lifts nothing it did not set; `record` appends and the `status` command's exit code; the feeder (a run's cost lands once, a failed run records nothing, over the cap stops the autopilot, the next KST day starts at zero); the unit text board-create renders for the watcher.

    tests/run-suite brain_spend          -> exit 0 / 1"""
import contextlib, datetime as dt, io, json, os, pathlib, sys, traceback

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
from decimal import Decimal as D
from stackshot.core import brain_spend as bs, board_create as bc

T = pathlib.Path(_scratch.mkdtemp(prefix="brainspend-"))
fails, ran = [], []
KST = dt.timezone(dt.timedelta(hours=9))


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""), flush=True)


def at(y, mo, d, h=12, mi=0, s=0):
    return dt.datetime(y, mo, d, h, mi, s, tzinfo=KST).timestamp()


NOON = at(2026, 11, 29)
LOG = T / "brain-spend.log"


def write(*events, raw=""):
    LOG.write_text("".join(json.dumps({"t": t, "kind": k, "usd": str(u)}) + "\n" for t, k, u in events) + raw, encoding="utf-8")


def run_at(now, cap=D(10)):
    return bs.status(LOG, cap, now)


def part_cap():
    write((NOON, "claude", "9.99"))
    s = run_at(NOON)
    check("9.99 runs", s.run and s.total == D("9.99"), s)
    write((NOON, "claude", "9.99"), (NOON, "voyage", "0.01"))
    s = run_at(NOON)
    check("10.00 stops, with the cap line", not s.run and "cap of $10.00" in s.why and "stopped" in s.line, s.line)
    write((NOON, "claude", "10.50"))
    check("over the cap stops", not run_at(NOON).run)
    write()
    s = run_at(NOON)
    check("an empty log runs at zero", s.run and s.total == 0 and s.line.startswith("claude $0.00, voyage $0.00 of $10.00 today"), s.line)


def part_kinds():
    write((NOON, "claude", "6.10"), (NOON, "voyage", "3.90"))
    s = run_at(NOON)
    check("claude and voyage are counted apart", s.claude == D("6.10") and s.voyage == D("3.90"), s)
    check("and their sum is what reaches the cap: 6.10 + 3.90 = 10.00 stops", not s.run, s.line)
    write((NOON, "claude", "6.10"), (NOON, "voyage", "3.89"))
    check("6.10 + 3.89 runs", run_at(NOON).run)
    check("the line names both", "claude $6.10, voyage $3.89 of $10.00 today" in run_at(NOON).line, run_at(NOON).line)
    write((NOON, "claude", "0.1"), (NOON, "claude", "0.2"), (NOON, "voyage", "9.69"))
    check("decimals add exactly (0.1 + 0.2 + 9.69 < 10 is false: it is 9.99)", run_at(NOON).total == D("9.99") and run_at(NOON).run)


def part_rollover():
    before, after = at(2026, 11, 29, 23, 59, 59), at(2026, 11, 30, 0, 0, 0)
    write((at(2026, 11, 29, 20), "claude", "10"))
    check("stopped at 23:59:59 KST", not run_at(before).run)
    s = run_at(after)
    check("resumed at 00:00:00 KST with zero spent", s.run and s.total == 0 and s.day == "2026-11-30", s.line)
    write((at(2026, 11, 29, 20), "claude", "10"), (at(2026, 11, 30, 0, 0, 1), "voyage", "4"))
    s = run_at(after + 5)
    check("the new day counts only its own events", s.total == D("4") and s.run, s.line)
    # 2026-11-29 15:00 UTC is 2026-11-30 00:00 KST: the day is KST, not UTC
    utc_edge = dt.datetime(2026, 11, 29, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp()
    check("the day is a KST day, not a UTC one", bs.day_of(utc_edge) == "2026-11-30" and bs.day_of(utc_edge - 1) == "2026-11-29")


def part_fail_closed():
    LOG.unlink(missing_ok=True)
    s = run_at(NOON)
    check("a missing log stops rather than runs", not s.run and "missing" in s.why, s.line)
    write((NOON, "claude", "1"), raw="not json\n")
    check("a line that cannot be read stops", not run_at(NOON).run)
    write(raw=json.dumps({"t": NOON, "kind": "gemini", "usd": "1"}) + "\n")
    check("an unknown kind stops", not run_at(NOON).run)
    write(raw=json.dumps({"t": NOON, "kind": "claude", "usd": "-1"}) + "\n")
    check("a negative amount stops", not run_at(NOON).run)
    write()
    for bad in (None, "10", True, False, 0, -5, float("nan"), float("inf"), [10], {"a": 1}):
        check(f"cap value {bad!r} reads as off", bs.cap_of(bad) is None)
    for good, want in ((10, D(10)), (0.05, D("0.05")), (12.5, D("12.5"))):
        check(f"cap value {good!r} is read", bs.cap_of(good) == want)
    s = run_at(NOON, None)
    check("off refuses the model steps even with nothing spent", not s.run and "off means refused" in s.why and "no cap" in s.line, s.line)
    cfg = T / "stackshot.toml"
    cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 10\n"); check("config: 10 is the cap", bs.read_cap(cfg) == D(10))
    cfg.write_text('[brain_db]\nspend_cap_usd_per_day = "ten"\n'); check("config: a string is off", bs.read_cap(cfg) is None)
    cfg.write_text("[brain_db]\n# spend_cap_usd_per_day =\n"); check("config: an unset key is off", bs.read_cap(cfg) is None)
    cfg.write_text("[brain_db\n"); check("config: a file that does not parse is off", bs.read_cap(cfg) is None)
    check("config: a missing file is off", bs.read_cap(T / "none.toml") is None)


def part_record_and_cli():
    LOG.unlink(missing_ok=True)
    bs.record(LOG, "claude", "0.25", now=NOON); bs.record(LOG, "voyage", 0.5, now=NOON)
    check("record appends one line per event", len(LOG.read_text().splitlines()) == 2 and oct(LOG.stat().st_mode & 0o777) == "0o600")
    check("record then status add up", run_at(NOON).total == D("0.75"), run_at(NOON).line)
    for args in (("gemini", "1"), ("claude", "-1"), ("claude", "nan")):
        try:
            bs.record(LOG, *args); ok = False
        except ValueError:
            ok = True
        check(f"record refuses {args}", ok)
    cfg = T / "c.toml"
    cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 0.5\n")
    LOG.unlink()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = bs.main(["status", "--log", str(LOG), "--config", str(cfg)])
    check("status exits 3 on a missing log", code == bs.STOP_EXIT, out.getvalue())
    with contextlib.redirect_stdout(out):
        check("the record command exits 0", bs.main(["record", "--log", str(LOG), "claude", "0.6"]) == 0)
        code = bs.main(["status", "--log", str(LOG), "--config", str(cfg)])
        gone = bs.main(["status", "--log", str(LOG), "--config", str(T / "none.toml")])
    check("status exits 3 at the cap, and 3 with a config that is not there", code == bs.STOP_EXIT and gone == bs.STOP_EXIT, out.getvalue())
    cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 5\n")
    with contextlib.redirect_stdout(out):
        under = bs.main(["status", "--log", str(LOG), "--config", str(cfg)])
    check("status exits 0 under the cap", under == 0)


def part_enforce():
    calls, said = [], []
    held = [False]      # whether the fake autopilot already holds a pause the cap did not set
    real = bs.enforce
    bs.enforce = lambda *a, **k: real(*a, probe=lambda g, e: held[0], **k)
    try:
        _enforce_checks(calls, said, held)
    finally:
        bs.enforce = real


def _enforce_checks(calls, said, held):
    def runner(argv, env):
        calls.append((argv[1:], env.get("GBRAIN_HOME")))
        return 0
    cfg = T / "e.toml"; cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 10\n")
    state = LOG.with_name(bs.STATE_NAME); state.unlink(missing_ok=True)
    write((NOON, "claude", "9.99"))
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON, runner, said.append)
    check("under the cap nothing is paused", calls == [] and not state.exists())
    write((NOON, "claude", "10"))
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON, runner, said.append)
    check("at the cap the autopilot is paused once, in the board's own GBRAIN_HOME",
          len(calls) == 1 and calls[0][0][:2] == ["autopilot", "pause"] and calls[0][1] == "/h/gb" and state.exists(), calls)
    check("and the log line says so", len(said) == 1 and "stopped" in said[0], said)
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON + 60, runner, said.append)
    check("a second pass at the cap does nothing more", len(calls) == 1, calls)
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 0, 0, 1), runner, said.append)
    check("after midnight KST the autopilot is resumed and the mark removed", calls[-1][0] == ["autopilot", "resume"] and not state.exists() and said[-1].startswith("resumed"), (calls, said))
    n = len(calls)
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 0, 5), runner, said.append)
    check("a pause the owner set (no mark of ours) is never lifted", len(calls) == n)
    cfg.write_text("[brain_db]\n")
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 1), runner, said.append)
    check("a board with no cap value is paused", calls[-1][0][:2] == ["autopilot", "pause"] and state.exists(), calls)
    state.unlink(missing_ok=True)
    failed = []
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 1), lambda a, e: 1, failed.append)
    check("a failed pause leaves no mark, so the next pass tries again", not state.exists() and failed and "could not pause" in failed[0], failed)
    # a pause the owner put on by hand before the cap trips is not taken over, so the day's rollover does not lift it
    state.unlink(missing_ok=True); calls.clear(); said.clear(); held[0] = True
    write((NOON, "claude", "10"))
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON, runner, said.append)
    check("a hand pause is not paused again or marked", calls == [] and not state.exists() and said and "already paused" in said[0], (calls, said))
    bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 0, 1), runner, said.append)
    check("and the rollover leaves it paused", calls == [] and not state.exists(), calls)


def part_feed():
    """The ledger of the brain's model calls feeds the Voyage meter: once, only what succeeded, over the cap it stops the autopilot, and the next KST day starts at zero."""
    led, off = T / bs.AI_CALLS_NAME, T / bs.OFFSET_NAME
    for f in (LOG, led, off):
        f.unlink(missing_ok=True)

    def call(t, tokens, outcome="ok", kind="embedding", model="voyage:voyage-4"):
        iso = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return json.dumps({"ts": iso, "kind": kind, "outcome": outcome, "model": model, "input_tokens": tokens, "output_tokens": 0}) + "\n"

    def add(*lines):
        with open(led, "a", encoding="utf-8") as f:
            f.write("".join(lines))

    add(call(NOON, 1_000_000), call(NOON + 1, 500_000))
    got = bs.feed(LOG, led)
    check("a run's cost lands in the log: 1.5M tokens of voyage-4 at 0.06 a million is 0.09", got == D("0.09") and run_at(NOON).voyage == D("0.09"), (got, LOG.read_text()))
    check("as one voyage event", len(LOG.read_text().splitlines()) == 1 and json.loads(LOG.read_text())["kind"] == "voyage")
    check("a second pass over the same ledger records nothing more", bs.feed(LOG, led) == 0 and run_at(NOON).voyage == D("0.09"))
    add(call(NOON + 2, 2_000_000, outcome="error"), call(NOON + 3, "unknown"), call(NOON + 4, 3_000_000, kind="chat", model="anthropic:claude"))
    check("a failed call, one with no token count and a chat call record nothing", bs.feed(LOG, led) == 0 and run_at(NOON).voyage == D("0.09"), LOG.read_text())
    whole = call(NOON + 5, 1_000_000)
    add(whole[:-30])
    check("a half-written last line waits", bs.feed(LOG, led) == 0 and run_at(NOON).voyage == D("0.09"))
    add(whole[-30:])
    check("and is counted once it is whole", bs.feed(LOG, led) == D("0.06") and run_at(NOON).voyage == D("0.15"), run_at(NOON).line)
    add(call(NOON + 6, 1_000_000, model="voyage:voyage-9"))
    check("a model the table lacks is charged at the dearest listed rate", bs.feed(LOG, led) == D("0.12"))
    # over the cap: the autopilot is stopped by enforce
    cfg = T / "feed.toml"; cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 10\n")
    state = LOG.with_name(bs.STATE_NAME); state.unlink(missing_ok=True)
    calls = []
    runner = lambda argv, env: (calls.append(argv[1:3]), 0)[1]
    add(call(NOON + 7, 200_000_000))
    check("a 200M token run is 12 dollars", bs.feed(LOG, led) == D("12"))
    st = bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON + 10, runner, lambda m: None, lambda g, e: False)
    check("a cost over the cap makes enforce stop the autopilot", not st.run and calls == [["autopilot", "pause"]] and state.exists(), (st.line, calls))
    # the next KST day starts at zero and resumes
    day2 = at(2026, 11, 30, 0, 0, 1)
    st = bs.enforce(LOG, cfg, "gbrain", "/h/gb", day2, runner, lambda m: None, lambda g, e: False)
    check("the next KST day starts at zero and the autopilot resumes", st.run and st.total == 0 and calls[-1] == ["autopilot", "resume"], (st.line, calls))
    add(call(day2 + 5, 1_000_000))
    bs.feed(LOG, led)
    check("and that day counts only its own run", run_at(day2 + 10).voyage == D("0.06"), run_at(day2 + 10).line)
    # one pass over a ledger that spans midnight records each day on its own day
    for f in (LOG, led, off):
        f.unlink(missing_ok=True)
    add(call(at(2026, 11, 29, 23, 59, 58), 1_000_000), call(at(2026, 11, 30, 0, 0, 2), 2_000_000))
    bs.feed(LOG, led)
    check("a pass across midnight KST puts each day's cost on its own day", run_at(at(2026, 11, 29, 23, 59, 59)).voyage == D("0.06") and run_at(at(2026, 11, 30, 1)).voyage == D("0.12"))
    led.write_text(call(at(2026, 11, 30, 2), 1_000_000))
    check("a ledger that was cut short is read from its start", bs.feed(LOG, led) == D("0.06"))
    for f in (LOG, led, off):
        f.unlink(missing_ok=True)
    far = json.dumps({"ts": "9999-12-31T23:59:59Z", "kind": "embedding", "outcome": "ok", "model": "voyage:voyage-4", "input_tokens": 5_000_000}) + "\n"
    add(call(NOON, 1_000_000), far, call(NOON + 1, 1_000_000))
    check("a line with a ts out of the clock's range is skipped and the rest are counted", bs.feed(LOG, led) == D("0.12"), LOG.read_text())
    # the loop: a feed that raises still lets enforce run, and the autopilot is paused at the cap
    cfg2 = T / "loop.toml"; cfg2.write_text("[brain_db]\nspend_cap_usd_per_day = 0.05\n")
    st2 = LOG.with_name(bs.STATE_NAME); st2.unlink(missing_ok=True)
    seen = []
    real_feed, real_enf = bs.feed, bs.enforce
    bs.feed = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    bs.enforce = lambda *a, **k: seen.append("enforce")
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            bs.watch_pass(LOG, None, cfg2, "gbrain", "/h/gb")
    finally:
        bs.feed, bs.enforce = real_feed, real_enf
    check("a feed that raises still lets enforce run in the loop", seen == ["enforce"] and "feed failed" in err.getvalue(), (seen, err.getvalue()))
    led.unlink()
    check("a missing ledger records nothing", bs.feed(LOG, led) == 0)


def part_unit():
    text = bc.spend_unit_text("lab", "/opt/gb/gbrain", pathlib.Path("/b/lab/stackshot.toml"), pathlib.Path("/b/lab/brain-spend.log"), pathlib.Path("/b/lab/gbrain"), pathlib.Path("/opt/stackshot"))
    check("the unit text runs the watcher on the board's own log, config and gbrain home",
          "ExecStart=/usr/bin/python3 -m stackshot.core.brain_spend watch --log /b/lab/brain-spend.log --config /b/lab/stackshot.toml --gbrain /opt/gb/gbrain --gbrain-home /b/lab/gbrain" in text
          and "WorkingDirectory=/opt/stackshot" in text and "Restart=on-failure" in text, text)
    bu = bc.brain_unit_text("lab", "/opt/gb/gbrain", pathlib.Path("/b/lab/secrets/brain.env"), pathlib.Path("/b/lab/gbrain"), 8052, pathlib.Path("/b/lab/brain-ai-calls.jsonl"))
    check("the brain's unit points the call ledger at the file the watcher reads", "Environment=GBRAIN_AI_CALL_LOG=/b/lab/brain-ai-calls.jsonl\n" in bu, bu)
    check("the unit names its board", "stackshot-spend-lab.service" in text and "Description=gbrain spend cap for the stackshot board lab" in text)


try:
    for part in (part_cap, part_kinds, part_rollover, part_fail_closed, part_record_and_cli, part_enforce, part_feed, part_unit):
        try:
            part()
        except Exception:      # noqa: BLE001
            check(f"{part.__name__} ran to its end", False, traceback.format_exc()[-1500:])
finally:
    pass

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
