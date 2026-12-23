"""Scenario test for the browser checks' one workflow (.github/workflows/browser.yml) and the plan it runs (tools/browser_plan.py): that every
check the nine old workflows ran is still run, on exactly the paths its old filter had, that a merge-queue entry runs brief and nothing else of them,
that a manual run runs every check, that the gate reports always, and that no old workflow file or name is left behind. The workflow file is read as YAML;
the plan tool is run on file lists. No browser runs here (the checks themselves run in CI).

    tests/run-suite browser_workflow   (or python3 with pyyaml)   → exit 0 / 1"""
import importlib.util, os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import yaml
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("browser_plan", os.path.join(STACK, "tools", "browser_plan.py")); bp = importlib.util.module_from_spec(spec); spec.loader.exec_module(bp)
WF_DIR = pathlib.Path(STACK, ".github", "workflows")
wf_text = (WF_DIR / "browser.yml").read_text(encoding="utf-8"); wf = yaml.safe_load(wf_text)
on = wf.get("on", wf.get(True))      # YAML 1.1 reads a bare `on` as True

# ================================================================= 1. the paths of each old workflow, as they were before they were joined
COMMON = {"stackshot.example.toml", "tests/_*.py", "tests/run-suite", "pyproject.toml", "uv.lock"}
OLD = {   # the `paths:` of each deleted workflow, less its own file (and of `account_pages`, `font_slices` and `release_stage`, added later with the same shape)
    "account_pages": {"stackshot/web/**", "tests/account_pages_check.py", "tests/runners_hold_check.py"} | COMMON,
    "all_boards": {"stackshot/web/**", "shared/**", "tests/all_boards_check.py", "tests/down_board_check.py", "tests/item_address_check.py", "tests/header_search_check.py"} | COMMON,
    "fragment": {"stackshot/web/**", "tests/fragment_check.py"} | COMMON,
    "answer_frame": {"stackshot/**", "tests/answer_frame_check.py"} | COMMON,
    "brief": {"stackshot/**", "tests/brief_check.py"} | COMMON,
    "canvas": {"stackshot/**", "tests/embedded_links_check.py", "tests/canvas_check.py", "tests/decision_block_check.py"} | COMMON,
    "explain": {"stackshot/web/**", "shared/**", "tests/explain_check.py"} | COMMON,
    "font_slices": {"stackshot/web/**", "fonts/**", "tests/font_slices_check.py"} | COMMON,
    "home_look": {"stackshot/web/**", "stackshot/core/**", "shared/**", "tests/home_look_check.py", "tests/dark_default_check.py", "tests/hcard_height_check.py"} | COMMON,
    "link_chips": {"stackshot/web/**", "stackshot/model/ref_links.py", "shared/**", "stackshot.example.toml.d/**", "tests/link_chips_check.py"} | COMMON,
    "main_user": {"stackshot/web/**", "stackshot/core/**", "stackshot/service/**", "shared/**", "tests/main_user_check.py"} | COMMON,
    "pending_buttons": {"stackshot/web/**", "stackshot/service/**", "shared/**", "tests/pending_buttons_check.py"} | COMMON,
    "release_stage": {"stackshot/web/**", "stackshot/core/**", "stackshot/audit/busy_hold.py", "shared/**", "tests/release_stage_check.py"} | COMMON,   # added later, like account_pages
}
check("the plan has the nine old workflows' checks, the three added later, and no other", set(bp.FILTERS) == set(OLD), sorted(bp.FILTERS))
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
    "stackshot/web/ui/brief.py": ALL, "stackshot/core/x.py": {"answer_frame", "brief", "canvas", "home_look", "main_user", "release_stage"},
    "stackshot/audit/busy_hold.py": {"answer_frame", "brief", "canvas", "release_stage"}, "tests/release_stage_check.py": {"release_stage"},
    "stackshot/model/ref_links.py": {"answer_frame", "brief", "canvas", "link_chips"},
    "stackshot/service/x.py": {"answer_frame", "brief", "canvas", "main_user", "pending_buttons"}, "stackshot/other/x.py": {"answer_frame", "brief", "canvas"},
    "shared/x.js": {"all_boards", "explain", "home_look", "link_chips", "main_user", "pending_buttons", "release_stage"},
    "tests/canvas_check.py": {"canvas"}, "tests/embedded_links_check.py": {"canvas"}, "tests/decision_block_check.py": {"canvas"}, "tests/home_look_check.py": {"home_look"},
    "tests/dark_default_check.py": {"home_look"}, "tests/account_pages_check.py": {"account_pages"}, "tests/runners_hold_check.py": {"account_pages"}, "tests/fragment_check.py": {"fragment"}, "tests/font_slices_check.py": {"font_slices"}, "fonts/slices.json": {"font_slices"}, "tests/hcard_height_check.py": {"home_look"}, "tests/main_user_check.py": {"main_user"}, "tests/brief_check.py": {"brief"},
    "tests/explain_check.py": {"explain"}, "tests/all_boards_check.py": {"all_boards"}, "tests/item_address_check.py": {"all_boards"}, "tests/header_search_check.py": {"all_boards"}, "tests/answer_frame_check.py": {"answer_frame"}, "tests/pending_buttons_check.py": {"pending_buttons"}, "tests/link_chips_check.py": {"link_chips"},
    "tests/_home_look.py": ALL, "tests/run-suite": ALL, "pyproject.toml": ALL, "uv.lock": ALL, "stackshot.example.toml": ALL, "stackshot.example.toml.d/010-instance.toml": {"link_chips"},
    "tests/sub/_x.py": set(), "tests/other_scenario.py": set(), "README.md": set(), "docs/board-ui.md": set(), "CONTRIBUTING.md": set(), ".github/workflows/tests.yml": set(),
    ".github/workflows/browser.yml": ALL, ".github/actions/browser-setup/action.yml": ALL, "tools/browser_plan.py": ALL,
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
check("the pull_request trigger has no paths filter (the plan job decides)", "paths" not in (on["pull_request"] or {}) and "paths-ignore" not in (on["pull_request"] or {}), on["pull_request"])
check("the concurrency group is per pull request (or ref) and cancels the older run, as the old workflows did",
      wf["concurrency"]["cancel-in-progress"] is True and "github.event.pull_request.number" in wf["concurrency"]["group"] and "github.ref" in wf["concurrency"]["group"], wf["concurrency"])
check("the jobs are plan, home-look, light-checks, brief-queue, one-check and browser-gate", set(jobs) == {"plan", "home-look", "light-checks", "brief-queue", "one-check", "browser-gate"}, sorted(jobs))
check("brief-queue runs on merge_group only, and runs brief_check and nothing else",
      jobs["brief-queue"]["if"].strip().replace("${{", "").replace("}}", "").strip() == "github.event_name == 'merge_group'" and re.findall(r"tests/run-suite (\w+)", str(jobs["brief-queue"])) == ["brief_check"], jobs["brief-queue"].get("if"))
for j in ("home-look", "light-checks"):
    check(f"{j} never runs on merge_group, and runs only when the plan asks for one of its checks",
          "needs.plan.outputs" in str(jobs[j]["if"]) and jobs[j]["needs"] == "plan" and "github.event_name != 'merge_group'" in str(jobs[j]["if"]) and jobs["plan"]["if"].replace(" ", "") == "${{github.event_name!='merge_group'}}", (jobs[j].get("if"), jobs["plan"].get("if")))
SUITES = {"home-look": ["home_look_check", "dark_default_check", "hcard_height_check"],
          "light-checks": ["all_boards_check", "down_board_check", "item_address_check", "header_search_check", "answer_frame_check", "brief_check", "canvas_check", "embedded_links_check", "decision_block_check", "explain_check", "link_chips_check", "main_user_check", "pending_buttons_check", "account_pages_check", "runners_hold_check", "fragment_check", "font_slices_check", "release_stage_check"]}
for j, want in SUITES.items():
    check(f"{j} runs its checks by tests/run-suite, each as its own step", sorted(re.findall(r"tests/run-suite (\w+)", str(jobs[j]))) == sorted(want), re.findall(r"tests/run-suite (\w+)", str(jobs[j])))
home_steps = [s for s in jobs["home-look"]["steps"] if "tests/run-suite" in str(s.get("run", ""))]
light_steps = [s for s in jobs["light-checks"]["steps"] if "tests/run-suite" in str(s.get("run", ""))]
check("a check step of light-checks runs after an earlier one failed (not cancelled), so one failure hides no other, and only when the plan asks for it",
      all("!cancelled()" in str(s.get("if", "")) and "needs.plan.outputs." in str(s.get("if", "")) for s in light_steps) and len(light_steps) == 18, [s.get("if") for s in light_steps])
check("a check step of home-look likewise", all("!cancelled()" in str(s.get("if", "")) for s in home_steps) and len(home_steps) == 3, [s.get("if") for s in home_steps])
check("each check keeps its old time budget: 15 minutes a check, 20 for main_user, as step timeouts",
      all(s["timeout-minutes"] == (20 if "main_user_check" in s["run"] else 15) for s in home_steps + light_steps), [(s["run"], s.get("timeout-minutes")) for s in home_steps + light_steps])
check("each job's own timeout holds its checks' budgets", jobs["home-look"]["timeout-minutes"] >= 45 and jobs["light-checks"]["timeout-minutes"] >= 110 and jobs["brief-queue"]["timeout-minutes"] >= 15, {j: jobs[j].get("timeout-minutes") for j in jobs})
uploads = {j: [s for s in jobs[j]["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact")] for j in ("home-look", "light-checks", "brief-queue")}
check("each job that draws screenshots uploads them even after a failure, and a run with none uploads nothing", all(len(u) == 1 and u[0]["if"] == "always()" and u[0]["with"]["if-no-files-found"] == "ignore" for u in uploads.values()), uploads)
for env_name in ("ALL_BOARDS_SHOTS", "ANSWER_FRAME_SHOTS", "BRIEF_SHOTS", "CANVAS_SHOTS", "EXPLAIN_SHOTS", "LINK_CHIPS_SHOTS", "MAIN_USER_SHOTS", "ACCOUNT_PAGES_SHOTS", "RELEASE_STAGE_SHOTS"):
    check(f"{env_name} is a folder under the uploaded one in light-checks", f"'{env_name}'" in str(jobs["light-checks"]["steps"]) and "browser-shots" in str(jobs["light-checks"]["steps"]), env_name)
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
check("browser-gate reports always and needs every other job", str(gate["if"]).replace("${{", "").replace("}}", "").strip() == "always()" and set(gate["needs"]) == set(jobs) - {"browser-gate"}, (gate.get("if"), gate.get("needs")))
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

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: browser_workflow, {len(ran)} checks"); sys.exit(0)
