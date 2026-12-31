#!/usr/bin/env python3
"""Run the `light-checks` job's browser checks in two parallel lanes (.github/workflows/browser.yml).

Standard library only. CHECKS is the job's list: each check by tests/run-suite, with the plan output that asks for it, its own time
budget and its screenshot folder. The two lanes take from one queue in the list's order (longest first), so they end close together
whatever part of the list the plan asks for. A lane is one process at a time, with its own output file, and tests/run-suite gives
each check a TMPDIR, a server port and a browser profile of its own.

A check's output is printed whole when it ends (a passed one folded, a failed one open), so two lanes never interleave. A check
that fails or passes its budget does not stop the others; the exit code is 1 when any did not pass.

    PLAN='{"brief": "true"}' python3 tools/browser_lanes.py     # PLAN: the plan job's outputs as JSON"""
import fcntl, json, os, pathlib, signal, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
LANES = 2

# (check, the plan output that asks for it, minutes, (screenshot variable, folder under $RUNNER_TEMP/browser-shots) or None), longest first
CHECKS = (
    ("phone_width_check", "phone_width", 15, ("PHONE_WIDTH_SHOTS", "phone-width")),      # every page at phone and PC widths
    ("brief_check", "brief", 15, ("BRIEF_SHOTS", "brief")),                             # the item brief
    ("all_boards_check", "all_boards", 15, ("ALL_BOARDS_SHOTS", "all-boards")),         # the all-boards view at /
    ("explain_check", "explain", 15, ("EXPLAIN_SHOTS", "explain")),                     # the explainer "?"
    ("main_user_check", "main_user", 20, ("MAIN_USER_SHOTS", "main-user")),             # the board's main user (docs/main-user-check.md)
    ("fragment_check", "fragment", 15, ("FRAGMENT_SHOTS", "fragment")),                 # the board root and the item page as fragments for a shell
    ("answer_frame_check", "answer_frame", 15, ("ANSWER_FRAME_SHOTS", "answer-frame")), # the answer frame
    ("canvas_check", "canvas", 15, ("CANVAS_SHOTS", "canvas")),                         # the canvas
    ("link_chips_check", "link_chips", 15, ("LINK_CHIPS_SHOTS", "link-chips")),         # the reference-link chips of a decision
    ("pending_buttons_check", "pending_buttons", 15, None),                             # buttons that go pending; it saves under $RUNNER_TEMP itself
    ("item_address_check", "all_boards", 15, None),                                     # an item's one address, followed
    ("embedded_links_check", "canvas", 15, ("CANVAS_SHOTS", "canvas")),                 # links in a canvas (docs/canvas.md)
    ("down_board_check", "all_boards", 15, None),                                       # the all-boards view while a board cannot be reached
    ("decision_block_check", "canvas", 15, ("CANVAS_SHOTS", "canvas")),                 # the decision block (docs/canvas.md)
    ("account_pages_check", "account_pages", 15, ("ACCOUNT_PAGES_SHOTS", "account-pages")),   # Runners and Audits
    ("header_search_check", "all_boards", 15, None),                                    # who gets a search box in the header
    ("live_redraw_check", "all_boards", 15, None),                                      # an open page draws a change at once
    ("font_slices_check", "font_slices", 15, None),                                     # the code font's slices (fonts/README.md)
    ("release_stage_check", "release_stage", 15, ("RELEASE_STAGE_SHOTS", "release-stage")),   # the stage on a Queued for release row
    ("runners_hold_check", "account_pages", 15, None),                                  # the runners page while GitHub reads are held
    ("runners_graph_check", "account_pages", 15, ("RUNNERS_GRAPH_SHOTS", "runners-graph")),   # one read for the route line and table; the decision cards' graphs
    ("runners_slots_check", "account_pages", 15, ("RUNNERS_SLOTS_SHOTS", "runners-slots")),   # the test slots under the runners
    ("invite_expiry_check", "invite_expiry", 15, ("INVITE_EXPIRY_SHOTS", "invite-expiry")),   # the sign-in refusal of an expired invitation
    ("memo_box_attach_check", "memo_box_attach", 15, None),                             # the files of a note in a note box
    ("member_pages_check", "member_pages", 15, ("MEMBER_PAGES_SHOTS", "member-pages")),       # home, Closed, a refusal and the left menu as a member of another board
    ("panel_order_check", "item_flows", 15, None),                                          # the side panel's section order
    ("rendered_line_check", "item_flows", 15, None),                                        # the header's "rendered ... ago" line
    ("panel_history_check", "item_flows", 15, None),                                        # what the side panel reads from the store
    ("home_sent_notice_link_check", "item_flows", 15, None),                                # the notice after a move from a home row
    ("answer_back_check", "item_flows", 15, None),                                          # Back after an answer, the send's busy and refused states, the send keys
    ("home_send_folds_check", "item_flows", 15, None),                                      # a send from a home row and the live swap after it leave every fold as it was
    ("brief_perf_check", "brief", 15, None),                                                # what the item's brief costs the panel and the home build; no browser
)


def say(text):
    print(text, flush=True)


def signal_group(proc, sig):
    try: os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError): pass


def stop(procs, grace=10):
    """TERM to each check's process group, KILL to what is left after `grace` seconds."""
    for p in procs: signal_group(p, signal.SIGTERM)
    end = time.monotonic() + grace
    for p in procs:
        try: p.wait(max(0, end - time.monotonic()))
        except subprocess.TimeoutExpired: pass
    for p in procs:
        signal_group(p, signal.SIGKILL)
        p.wait()


def report(name, lane, result, seconds, log):
    text = log.read_bytes().decode("utf-8", "replace").rstrip()
    head = f"{name}: {result}, {seconds:.0f} s (lane {lane})"
    if result == "passed":
        say(f"::group::{head}\n{text}\n::endgroup::")
    else:
        say(f"::error::{head}\n----- output of {name} -----\n{text}\n----- end of {name} -----")


def run(jobs, command, logs, lanes=LANES, grace=10):
    """jobs: (name, budget in seconds, extra environment). command(name) -> argv. Returns [(name, result, seconds)]."""
    queue = list(jobs); busy = {}; done = []

    def finish(lane, result):
        name, proc, started, _, log = busy.pop(lane)
        done.append((name, result, time.monotonic() - started))
        report(name, lane, result, done[-1][2], log)

    try:
        while queue or busy:
            for lane in range(1, lanes + 1):
                if lane in busy or not queue: continue
                name, budget, extra = queue.pop(0)
                log = pathlib.Path(logs, name + ".log")
                with log.open("wb") as out:
                    proc = subprocess.Popen(command(name), cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                            env=dict(os.environ, PYTHONUNBUFFERED="1", **extra), start_new_session=True)
                busy[lane] = (name, proc, time.monotonic(), budget, log)
                say(f"lane {lane}: {name} started")
            time.sleep(0.2)
            for lane, (name, proc, started, budget, log) in list(busy.items()):
                rc = proc.poll()
                if rc is not None:
                    signal_group(proc, signal.SIGKILL)      # nothing of a finished check stays to slow or disturb the next
                    finish(lane, "passed" if rc == 0 else f"FAILED (exit {rc})")
                elif time.monotonic() - started > budget:
                    stop([proc], grace)
                    finish(lane, f"FAILED (over its {budget / 60:g} min)")
    finally:                                                # a cancelled job: stop what runs and show what it had printed
        if busy:
            stop([v[1] for v in busy.values()], min(grace, 3))
            for lane in list(busy): finish(lane, "STOPPED")
    return done


def planned(plan, runner_temp):
    jobs = []
    for name, key, minutes, shots in CHECKS:
        if plan.get(key) != "true": continue
        extra = {shots[0]: f"{runner_temp}/browser-shots/{shots[1]}"} if shots and runner_temp else {}
        jobs.append((name, minutes * 60, extra))
    return jobs


def main():
    jobs = planned(json.loads(os.environ["PLAN"]), os.environ.get("RUNNER_TEMP", ""))

    def cancelled(signum, frame):
        sys.exit(128 + signum)
    signal.signal(signal.SIGINT, cancelled); signal.signal(signal.SIGTERM, cancelled)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="browser-lanes-") as logs:
        lock = os.open(logs, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(lock, fcntl.LOCK_SH)
            done = run(jobs, lambda name: [str(ROOT / "tests" / "run-suite"), name], logs)
        finally:
            os.close(lock)
    failed = [n for n, result, _ in done if result != "passed"]
    say("")
    for name, result, seconds in done: say(f"{seconds:6.0f} s  {result:8}  {name}")
    say(f"browser lanes: {len(done)} checks in {time.monotonic() - started:.0f} s, " + (f"{len(failed)} FAILED: {', '.join(failed)}" if failed else "all passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
