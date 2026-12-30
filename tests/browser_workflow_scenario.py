"""Scenario test for the browser checks' one workflow (.github/workflows/browser.yml) and the plan it runs (tools/browser_plan.py): that every
check the nine old workflows ran is still run, on exactly the paths its old filter had, that a merge-queue entry runs brief and nothing else of them,
that a manual run runs every check, that the gate reports always, and that no old workflow file or name is left behind. The workflow file is read as YAML;
the plan tool is run on file lists. The two-lane runner of
light-checks (tools/browser_lanes.py) is run on stand-in commands. No browser runs here (the checks themselves run in CI).

    tests/run-suite browser_workflow   (or python3 with pyyaml)   → exit 0 / 1"""
import contextlib, importlib.util, io, os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch, yaml
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("browser_plan", os.path.join(STACK, "tools", "browser_plan.py")); bp = importlib.util.module_from_spec(spec); spec.loader.exec_module(bp)
spec = importlib.util.spec_from_file_location("browser_lanes", os.path.join(STACK, "tools", "browser_lanes.py")); bl = importlib.util.module_from_spec(spec); spec.loader.exec_module(bl)
WF_DIR = pathlib.Path(STACK, ".github", "workflows")
wf_text = (WF_DIR / "browser.yml").read_text(encoding="utf-8"); wf = yaml.safe_load(wf_text)
on = wf.get("on", wf.get(True))      # YAML 1.1 reads a bare `on` as True

# ================================================================= 1. the paths of each old workflow, as they were before they were joined
COMMON = {"stackshot.example.toml", "tests/_*.py", "tests/run-suite", "pyproject.toml", "uv.lock"}
OLD = {   # the `paths:` of each deleted workflow, less its own file (and of `account_pages`, `font_slices`, `release_stage` and `invite_expiry`, added later with the same shape)
    "account_pages": {"stackshot/web/**", "tests/account_pages_check.py", "tests/runners_hold_check.py", "tests/runners_graph_check.py", "tests/runners_slots_check.py"} | COMMON,
    "all_boards": {"stackshot/web/**", "shared/**", "tests/all_boards_check.py", "tests/down_board_check.py", "tests/item_address_check.py", "tests/header_search_check.py"} | COMMON,
    "fragment": {"stackshot/web/**", "tests/fragment_check.py"} | COMMON,
    "answer_frame": {"stackshot/**", "tests/answer_frame_check.py", "tests/answer_frame_stub.py"} | COMMON,
    "brief": {"stackshot/**", "tests/brief_check.py", "tests/brief_perf_check.py"} | COMMON,
    "canvas": {"stackshot/**", "tests/embedded_links_check.py", "tests/canvas_check.py", "tests/decision_block_check.py"} | COMMON,
    "explain": {"stackshot/web/**", "shared/**", "tests/explain_check.py"} | COMMON,
    "font_slices": {"stackshot/web/**", "fonts/**", "tests/font_slices_check.py"} | COMMON,
    "home_look": {"stackshot/web/**", "stackshot/core/**", "shared/**", "tests/home_look_check.py", "tests/dark_default_check.py", "tests/hcard_height_check.py", "tests/home_step_command_check.py", "tests/home_step_send_check.py"} | COMMON,
    "link_chips": {"stackshot/web/**", "stackshot/model/ref_links.py", "shared/**", "stackshot.example.toml.d/**", "tests/link_chips_check.py"} | COMMON,
    "main_user": {"stackshot/web/**", "stackshot/core/**", "stackshot/service/**", "shared/**", "tests/main_user_check.py"} | COMMON,
    "pending_buttons": {"stackshot/web/**", "stackshot/service/**", "shared/**", "tests/pending_buttons_check.py"} | COMMON,
    "release_stage": {"stackshot/web/**", "stackshot/core/**", "stackshot/audit/busy_hold.py", "shared/**", "tests/release_stage_check.py"} | COMMON,   # added later, like account_pages
    "invite_expiry": {"stackshot/web/**", "stackshot/core/**", "tests/invite_expiry_check.py"} | COMMON,   # added later too
    "memo_box_attach": {"stackshot/web/**", "shared/**", "tests/memo_box_attach_check.py"} | COMMON,   # added later
    "member_pages": {"stackshot/web/**", "shared/sala-menu.json", "tests/member_pages_check.py"} | COMMON,   # added later; the menu it walks is drawn from that record
    "item_flows": {"stackshot/**", "shared/**", "tests/panel_order_check.py", "tests/rendered_line_check.py", "tests/panel_history_check.py", "tests/home_sent_notice_link_check.py", "tests/answer_back_check.py", "tests/home_send_folds_check.py"} | COMMON,   # added later
    "phone_width": {"stackshot/**", "shared/**", "tests/phone_width_check.py"} | COMMON,   # added later
}
check("the plan has the nine old workflows' checks, the eight added later, and no other", set(bp.FILTERS) == set(OLD), sorted(bp.FILTERS))
check("each check's filter is its old workflow's paths, entry for entry", all(set(bp.FILTERS[n]) == OLD[n] for n in OLD), {n: sorted(set(bp.FILTERS[n]) ^ OLD[n]) for n in OLD if set(bp.FILTERS[n]) != OLD[n]})

def planned(event, files=(), check_name=""):
    env = dict(os.environ, EVENT=event, CHECK=check_name)
    r = subprocess.run([sys.executable, os.path.join(STACK, "tools", "browser_plan.py")], input="\n".join(files) + "\n", capture_output=True, text=True, env=env)
    return r.returncode, {k: v == "true" for k, v in (l.split("=") for l in r.stdout.split())}, r.stderr
def on_for(files):
    rc, got, err = planned("pull_request", files)
    return {n for n, v in got.items() if v} if rc == 0 else err
ALL = set(OLD)
cases = {   # a changed path -> the checks that run
    "stackshot/web/ui/brief.py": ALL, "stackshot/core/x.py": {"answer_frame", "brief", "canvas", "home_look", "main_user", "release_stage", "invite_expiry", "item_flows", "phone_width"},
    "stackshot/audit/busy_hold.py": {"answer_frame", "brief", "canvas", "release_stage", "item_flows", "phone_width"}, "tests/release_stage_check.py": {"release_stage"}, "tests/invite_expiry_check.py": {"invite_expiry"},
    "stackshot/model/ref_links.py": {"answer_frame", "brief", "canvas", "link_chips", "item_flows", "phone_width"},
    "stackshot/service/x.py": {"answer_frame", "brief", "canvas", "main_user", "pending_buttons", "item_flows", "phone_width"}, "stackshot/other/x.py": {"answer_frame", "brief", "canvas", "item_flows", "phone_width"},
    "shared/x.js": {"all_boards", "explain", "home_look", "link_chips", "main_user", "memo_box_attach", "pending_buttons", "release_stage", "item_flows", "phone_width"},
    "tests/canvas_check.py": {"canvas"}, "tests/embedded_links_check.py": {"canvas"}, "tests/decision_block_check.py": {"canvas"}, "tests/home_look_check.py": {"home_look"},
    "tests/dark_default_check.py": {"home_look"}, "tests/account_pages_check.py": {"account_pages"}, "tests/runners_hold_check.py": {"account_pages"}, "tests/runners_graph_check.py": {"account_pages"}, "tests/runners_slots_check.py": {"account_pages"}, "tests/fragment_check.py": {"fragment"}, "tests/font_slices_check.py": {"font_slices"}, "fonts/slices.json": {"font_slices"}, "tests/hcard_height_check.py": {"home_look"}, "tests/main_user_check.py": {"main_user"}, "tests/brief_check.py": {"brief"}, "tests/brief_perf_check.py": {"brief"},
    "tests/explain_check.py": {"explain"}, "tests/all_boards_check.py": {"all_boards"}, "tests/item_address_check.py": {"all_boards"}, "tests/header_search_check.py": {"all_boards"}, "tests/answer_frame_check.py": {"answer_frame"}, "tests/pending_buttons_check.py": {"pending_buttons"}, "tests/link_chips_check.py": {"link_chips"},
    "tests/memo_box_attach_check.py": {"memo_box_attach"}, "tests/phone_width_check.py": {"phone_width"},
    "tests/panel_order_check.py": {"item_flows"}, "tests/rendered_line_check.py": {"item_flows"}, "tests/panel_history_check.py": {"item_flows"}, "tests/home_sent_notice_link_check.py": {"item_flows"}, "tests/answer_back_check.py": {"item_flows"}, "tests/home_send_folds_check.py": {"item_flows"},
    "tests/_home_look.py": ALL, "tests/run-suite": ALL, "pyproject.toml": ALL, "uv.lock": ALL, "stackshot.example.toml": ALL, "stackshot.example.toml.d/010-instance.toml": {"link_chips"},
    "tests/sub/_x.py": set(), "tests/other_scenario.py": set(), "README.md": set(), "docs/board-ui.md": set(), "CONTRIBUTING.md": set(), ".github/workflows/tests.yml": set(),
    ".github/workflows/browser.yml": ALL, ".github/actions/browser-setup/action.yml": ALL, "tools/browser_plan.py": ALL, "tools/browser_lanes.py": ALL,
}
bad = {p: (on_for([p]), want) for p, want in cases.items() if on_for([p]) != want}
check("a pull request runs exactly the checks whose old filter matched the changed path", not bad, bad)
check("several changed paths run the union of their checks", on_for(["README.md", "tests/canvas_check.py", "tests/explain_check.py"]) == {"canvas", "explain"}, on_for(["README.md", "tests/canvas_check.py", "tests/explain_check.py"]))
check("a pull request that changes nothing a check covers runs none, and the plan still says so for every check", planned("pull_request", ["docs/x.md"])[1] == {n: False for n in OLD}, planned("pull_request", ["docs/x.md"]))
check("a file list as long as the API's cap runs every check (it may be cut)", on_for([f"docs/{i}.md" for i in range(bp.API_FILE_CAP)]) == ALL)

# ================================================================= 2. the other events
check("merge_group runs brief and no other check", planned("merge_group")[1] == {n: n == "brief" for n in OLD}, planned("merge_group"))
check("workflow_dispatch runs every check, and none when it names a check to try (the one-check job runs that)", planned("workflow_dispatch")[1] == {n: True for n in OLD} and planned("workflow_dispatch", (), "phone_width_check")[1] == {n: False for n in OLD}, planned("workflow_dispatch"))
check("an event the plan does not know fails rather than guesses", planned("push")[0] != 0)

# ================================================================= 3. the workflow
jobs = wf["jobs"]
check("the workflow is named browser and runs on pull_request, merge_group and workflow_dispatch", wf["name"] == "browser" and set(on) == {"pull_request", "merge_group", "workflow_dispatch"}, on)
check("the pull_request trigger has no paths filter (the plan job decides)", "ready_for_review" in on["pull_request"]["types"] and "paths" not in (on["pull_request"] or {}) and "paths-ignore" not in (on["pull_request"] or {}), on["pull_request"])
check("the concurrency group is per pull request (or ref) and cancels the older run, as the old workflows did",
      wf["concurrency"]["cancel-in-progress"] is True and "github.event.pull_request.number" in wf["concurrency"]["group"] and "github.ref" in wf["concurrency"]["group"], wf["concurrency"])
check("the jobs are plan, home-look, light-checks, brief-queue, one-check and browser-gate", set(jobs) == {"plan", "home-look", "light-checks", "brief-queue", "one-check", "browser-gate"}, sorted(jobs))
check("brief-queue runs on merge_group only, and runs brief_check and nothing else",
      jobs["brief-queue"]["if"].strip().replace("${{", "").replace("}}", "").strip() == "github.event_name == 'merge_group'" and re.findall(r"tests/run-suite (\w+)", str(jobs["brief-queue"])) == ["brief_check"], jobs["brief-queue"].get("if"))
for j in ("home-look", "light-checks"):
    check(f"{j} never runs on merge_group, and runs only when the plan asks for one of its checks",
          "needs.plan.outputs" in str(jobs[j]["if"]) and jobs[j]["needs"] == "plan" and "github.event_name != 'merge_group'" in str(jobs[j]["if"]) and jobs["plan"]["if"].replace(" ", "") == "${{github.event_name!='merge_group'&&github.event.pull_request.draft!=true}}", (jobs[j].get("if"), jobs["plan"].get("if")))
home_want = ["home_look_check", "dark_default_check", "hcard_height_check", "home_step_command_check", "home_step_send_check"]
check("home-look runs its checks by tests/run-suite, each as its own step", sorted(re.findall(r"tests/run-suite (\w+)", str(jobs["home-look"]))) == sorted(home_want), re.findall(r"tests/run-suite (\w+)", str(jobs["home-look"])))
LIGHT = {   # each check of light-checks -> the plan output that asks for it
    "all_boards_check": "all_boards", "down_board_check": "all_boards", "item_address_check": "all_boards", "header_search_check": "all_boards", "answer_frame_check": "answer_frame", "brief_check": "brief",
    "brief_perf_check": "brief", "canvas_check": "canvas", "embedded_links_check": "canvas", "decision_block_check": "canvas", "explain_check": "explain", "link_chips_check": "link_chips", "main_user_check": "main_user",
    "pending_buttons_check": "pending_buttons", "account_pages_check": "account_pages", "runners_hold_check": "account_pages", "runners_graph_check": "account_pages", "runners_slots_check": "account_pages", "fragment_check": "fragment", "font_slices_check": "font_slices", "release_stage_check": "release_stage", "invite_expiry_check": "invite_expiry", "memo_box_attach_check": "memo_box_attach", "member_pages_check": "member_pages",
    "panel_order_check": "item_flows", "rendered_line_check": "item_flows", "panel_history_check": "item_flows", "home_sent_notice_link_check": "item_flows", "answer_back_check": "item_flows", "home_send_folds_check": "item_flows",
    "phone_width_check": "phone_width"}
check("light-checks' lanes hold its checks, each once, each asked for by its plan output", sorted(c[0] for c in bl.CHECKS) == sorted(LIGHT) and {c[0]: c[1] for c in bl.CHECKS} == LIGHT, [c[:2] for c in bl.CHECKS])
check("every check named exists", all(os.path.isfile(os.path.join(SCR, c[0] + ".py")) for c in bl.CHECKS), [c[0] for c in bl.CHECKS])
home_steps = [s for s in jobs["home-look"]["steps"] if "tests/run-suite" in str(s.get("run", ""))]
lane_steps = [s for s in jobs["light-checks"]["steps"] if "tools/browser_lanes.py" in str(s.get("run", ""))]
check("light-checks runs the lanes in one step, after a setup that succeeded, with the plan's outputs",
      len(lane_steps) == 1 and lane_steps[0]["run"] == "python3 tools/browser_lanes.py" and "!cancelled()" in lane_steps[0]["if"] and lane_steps[0]["env"] == {"PLAN": "${{ toJSON(needs.plan.outputs) }}"}, lane_steps)
check("a check step of home-look runs after an earlier one failed (not cancelled), so one failure hides no other", all("!cancelled()" in str(s.get("if", "")) for s in home_steps) and len(home_steps) == len(home_want), [s.get("if") for s in home_steps])
check("each check keeps its old time budget: 15 minutes a check, 20 for main_user",
      all(s["timeout-minutes"] == 15 for s in home_steps) and all(c[2] == (20 if c[0] == "main_user_check" else 15) for c in bl.CHECKS), ([s.get("timeout-minutes") for s in home_steps], [(c[0], c[2]) for c in bl.CHECKS]))
check("each job's own timeout holds its checks' budgets", jobs["home-look"]["timeout-minutes"] >= 45 and jobs["light-checks"]["timeout-minutes"] >= 110 and jobs["brief-queue"]["timeout-minutes"] >= 15, {j: jobs[j].get("timeout-minutes") for j in jobs})
uploads = {j: [s for s in jobs[j]["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact")] for j in ("home-look", "light-checks", "brief-queue")}
check("each job that draws screenshots uploads them even after a failure, and a run with none uploads nothing", all(len(u) == 1 and u[0]["if"] == "always()" and u[0]["with"]["if-no-files-found"] == "ignore" for u in uploads.values()), uploads)
every = {c[1]: "true" for c in bl.CHECKS}
shots = {k: v for _, _, extra in bl.planned(every, "/r") for k, v in extra.items()}
check("each check that draws screenshots gets a folder of its own under the one light-checks uploads",
      set(shots) == {"ALL_BOARDS_SHOTS", "ANSWER_FRAME_SHOTS", "BRIEF_SHOTS", "CANVAS_SHOTS", "EXPLAIN_SHOTS", "LINK_CHIPS_SHOTS", "MAIN_USER_SHOTS", "ACCOUNT_PAGES_SHOTS", "RELEASE_STAGE_SHOTS", "INVITE_EXPIRY_SHOTS", "FRAGMENT_SHOTS", "MEMBER_PAGES_SHOTS", "RUNNERS_GRAPH_SHOTS", "RUNNERS_SLOTS_SHOTS", "PHONE_WIDTH_SHOTS"}
      and len(set(shots.values())) == len(shots) and all(v.startswith("/r/browser-shots/") for v in shots.values()) and uploads["light-checks"][0]["with"]["path"].endswith("/browser-shots"), shots)
check("home-look's screenshots are the HOME_LOOK_SHOTS folder it uploads", "HOME_LOOK_SHOTS" in str(jobs["home-look"]) and "home-look-shots" in str(jobs["home-look"]))

# ================================================================= 4. the one shared setup, and the caches
action = yaml.safe_load(pathlib.Path(STACK, ".github/actions/browser-setup/action.yml").read_text(encoding="utf-8")); atext = str(action)
check("each check job (home-look, light-checks, brief-queue, one-check) checks out and then runs the one shared setup", all([s.get("uses") for s in jobs[j]["steps"][:3]].count("./.github/actions/browser-setup") == 1 and any("actions/checkout" in str(s.get("uses")) for s in jobs[j]["steps"][:3]) for j in ("home-look", "light-checks", "brief-queue", "one-check")))
check("the setup caches Chromium (~/.cache/ms-playwright) under a key with the locked playwright version, and uv's own cache",
      "~/.cache/ms-playwright" in atext and "actions/cache@" in atext and "steps.pw.outputs.version" in atext and "enable-cache" in atext and "uv.lock" in atext, atext[:600])
check("the setup installs the browser only on a cache miss and always the OS packages", "install --with-deps chromium" in atext and "install-deps chromium" in atext and "cache-hit" in atext, atext[:600])
check("the playwright version comes from the lock file, not a second copy", "uv.lock" in atext and "1.63" not in atext, atext[:300])

# ================================================================= 5. the gate
gate = jobs["browser-gate"]; gtext = str(gate)
check("browser-gate reports always, a draft aside, and needs every other job", str(gate["if"]).replace("${{", "").replace("}}", "").strip() == "always() && github.event.pull_request.draft != true" and set(gate["needs"]) == set(jobs) - {"browser-gate"}, (gate.get("if"), gate.get("needs")))
check("browser-gate fails on a failed or a cancelled job and passes a skipped one", "failure" in gtext and "cancelled" in gtext and "skipped" not in gtext.replace("skipped job", ""), gtext[:500])
check("browser-gate is not given a runner it needs a checkout for", not any("actions/checkout" in str(s.get("uses")) for s in gate["steps"]))

# ================================================================= 6. nothing of the old workflows is left
OLD_FILES = ["all-boards", "answer-frame", "brief", "canvas", "explain", "home-look", "link-chips", "main-user", "pending-buttons"]
check("the nine old workflow files are gone", not any((WF_DIR / f"{n}.yml").exists() for n in OLD_FILES), [n for n in OLD_FILES if (WF_DIR / f"{n}.yml").exists()])
tracked = subprocess.run(["git", "-C", STACK, "ls-files", "-z"], capture_output=True, text=True).stdout.split("\0")
pat = re.compile(r"(?:workflows/|\b)(?:" + "|".join(OLD_FILES) + r")\.yml")
mine = {"tests/browser_workflow_scenario.py", ".github/workflows/browser.yml", "tools/browser_plan.py"}   # these two say what they replace
left = {}
for f in tracked:
    if not f or f in mine: continue
    p = pathlib.Path(STACK, f)
    if not p.is_file(): continue
    try: t = p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError): continue
    m = [x for x in pat.findall(t) if x]
    if m: left[f] = sorted(set(m))
check("no tracked file names an old workflow file", not left, left)

# ================================================================= 7. the two lanes of light-checks, on stand-in commands
check("only the checks the plan asks for are run", [j[0] for j in bl.planned({"canvas": "true", "brief": "false"}, "")] == ["canvas_check", "embedded_links_check", "decision_block_check"], bl.planned({"canvas": "true", "brief": "false"}, ""))
tmp = _scratch.mkdtemp(prefix="browserlanes-")
MEET = "import os, sys, time\nopen(sys.argv[1], 'w').close()\nfor _ in range(600):\n    if os.path.exists(sys.argv[2]): break\n    time.sleep(0.05)\nelse: sys.exit(9)\n"
a_, b_ = os.path.join(tmp, "a"), os.path.join(tmp, "b")
FAKE = {"first": MEET + "print('first saw second')\n", "second": MEET + "print('second broke: the reason'); sys.exit(1)\n",
        "hangs": "import time\nprint('got this far')\ntime.sleep(60)\n", "after": "import os\nprint('ran', os.environ['X_SHOTS'])\n"}
ARGS = {"first": [a_, b_], "second": [b_, a_]}
out = io.StringIO()
with contextlib.redirect_stdout(out):
    done = bl.run([("first", 60, {}), ("second", 60, {}), ("hangs", 2, {}), ("after", 60, {"X_SHOTS": "there"})], lambda n: [sys.executable, "-c", FAKE[n], *ARGS.get(n, [])], tmp, grace=1)
text = out.getvalue(); got = {n: r for n, r, _ in done}
check("two checks run at the same time (each waits for the other to have started)", got.get("first") == "passed" and "first saw second" in text, (got, text))
check("a failed check is reported failed, with its own output whole under its name", got.get("second") == "FAILED (exit 1)" and "----- output of second -----\nsecond broke: the reason\n----- end of second -----" in text, (got, text))
check("a check over its budget is stopped and reported failed, with what it had printed", got.get("hangs", "").startswith("FAILED (over") and "got this far" in text, (got, text))
check("the checks after a failed one still run, with their own environment", got.get("after") == "passed" and "ran there" in text and len(done) == 4, (got, text))

def exit_of(body):
    """browser_lanes.main() on a tree whose tests/run-suite is `body`."""
    root = pathlib.Path(tmp, "tree"); (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "tests" / "run-suite").write_text("#!/bin/sh\n" + body + "\n"); (root / "tests" / "run-suite").chmod(0o755)
    (root / "tools").mkdir(exist_ok=True); (root / "tools" / "browser_lanes.py").write_text(pathlib.Path(STACK, "tools", "browser_lanes.py").read_text(encoding="utf-8"), encoding="utf-8")
    return subprocess.run([sys.executable, str(root / "tools" / "browser_lanes.py")], env=dict(os.environ, PLAN='{"canvas": "true"}', RUNNER_TEMP=tmp), capture_output=True, text=True, timeout=60)
ok, red = exit_of("echo ran $1"), exit_of('echo ran $1; [ "$1" != embedded_links_check ]')
check("the runner exits 0 when every check passed", ok.returncode == 0 and "3 checks" in ok.stdout, (ok.returncode, ok.stdout, ok.stderr))
check("the runner exits 1 when one check failed in either lane, and names it", red.returncode == 1 and "1 FAILED: embedded_links_check" in red.stdout, (red.returncode, red.stdout, red.stderr))

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: browser_workflow, {len(ran)} checks"); sys.exit(0)
