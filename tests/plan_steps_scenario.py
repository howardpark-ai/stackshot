"""Scenario test for the plan steps on a project's details page (web/plan_steps.py, ui/render_panel.py plan_html, routing_html) — made-up data, a temp folder, no live store, no network.

Covers:
  * the parser: a `Plan` heading's list items and sub-headings are steps, a step names its items as board#N, prose, nested details, fenced code and other sections are not steps;
  * the details page draws a Plan section, each step that links an item beside that item's live state (Your move / On agent / Waiting, Done / Dropped, and the mover), read from the store on every draw;
  * a state change on the item shows at the next draw with the page untouched; no status word is ever written to the page by the server;
  * a page with no plan draws no Plan section, and a step that names no item (or an id that is no item) draws plain.

    tests/run-suite plan_steps        -> exit 0 / 1"""
import html as _html, json, logging, os, pathlib, re, shutil, subprocess, sys, time
from urllib.parse import quote, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="boardtest-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
EMAIL = "user@example.org"
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "state/site", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True)
A, X, B, Y = ("22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444",
              "55555555-5555-4555-8555-555555555555")
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for u, n in
                                                      ((A, "alpha-main"), (X, "alpha-x"), (B, "beta-main"), (Y, "beta-x"))}))
def page_entry(name, agents): return {"title": name.title(), "name": name.title(), "org": "work", "tags": [], "type": "project", "session": agents[0], "status": "active", "board": [], "board_row": False,
                                      "updated": 1, "mirror": "https://example.invalid/" + name, "agents": {a: "builds" for a in agents}}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page_entry("alpha", ["alpha-main", "alpha-x"]),
                                                              "projects/beta": page_entry("beta", ["beta-main", "beta-x"])}}))
for k, v in (("alpha", "ALPHA"), ("beta", "BETA")):
    (T / f"brain/projects/{k}.md").write_text(f"---\ntitle: {k.title()}\n---\n# {k.title()}\n\n## Current state\n\n{v}-STATE.\n\n<!-- timeline -->\n- 2026-10-01 | old\n")

for d in ("store/g", "store/a", "fleet/a", "state/anchor-hub", "state/site", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True, exist_ok=True)
now0 = time.time()
B = "board" + "#"      # the id form is built here, so no literal item id stays in this file
def item(i, owner=A, status="open", **meta):
    su = now0 - 3600
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] step item {i}", "description": "- A thing\n- It lives here\n- Finished when it works", "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": owner, "project": "projects/alpha", "next": "alpha-main: do the step", "needs": ["alpha-main"], "state": "doing", "mover": "alpha-main", **meta}}))
item(7); item(8, status="completed", outcome="done", reason="the change is live"); item(9, status="completed", outcome="dropped", reason="not wanted")
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
PAGE = ("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA-STATE, see " + B + "7 in prose.\n\n## Plan\n\nThe plan in prose names " + B + "9 and is no step.\n\n"
        "1. Stage one: the loader, " + B + "8\n2. Stage two: the switch, " + B + "7\n   - a detail of stage two\n3. Stage three: the wait, no item yet\n4. Stage four: an unknown item, " + B + "555\n"
        "- [ ] Stage five: two items, " + B + "7 and " + B + "9\n```\n- not a step " + B + "7\n```\n\n## Notes\n\n- a bullet of another section, " + B + "8\n\n<!-- timeline -->\n- 2026-10-01 | old\n")
(T / "brain/projects/alpha.md").write_text(PAGE)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.web import plan_steps
ct = PAGE.split("<!-- timeline -->")[0]
st = plan_steps.steps(ct)
check("the parser reads the Plan section's five list steps and nothing else", [t.split(":")[0] for t, _ in st] == ["Stage one", "Stage two", "Stage three", "Stage four", "Stage five"], st)
check("a step names its items as board#N, once each, in order", [r for _, r in st] == [["" + B + "8"], ["" + B + "7"], [], ["" + B + "555"], ["" + B + "7", "" + B + "9"]], st)
check("no plan: no steps", plan_steps.steps("## Current state\n\n- a " + B + "7 line\n") == [] and plan_steps.steps(None) == [] and plan_steps.steps("") == [])
check("a sub-heading that names an item is a step, one that names none is not; the section ends at the next heading of its level",
      plan_steps.steps("## Plan\n### Stage 1 " + B + "3\n### Details\n- a step\n## After\n- " + B + "4\n") == [("Stage 1 " + B + "3", ["" + B + "3"]), ("a step", [])])
check("a step line is cut at the limit", len(plan_steps.steps("## Plan\n" + "- x\n" * 500)) == plan_steps.MAX_STEPS)

from stackshot.web.ui import render as r2
def draw():
    return r2.Board(str(T / "store")).routing_html("projects/alpha")
html = draw()
sec = html.split('data-fold="project.plan"', 1)[1].split("</details>", 1)[0] if 'data-fold="project.plan"' in html else ""
check("the details page has a Plan section, before Items", bool(sec) and html.index('data-fold="project.plan"') < html.index('data-fold="project.items"'), html[:300])
check("five steps are drawn", sec.count("<li>") == 5, sec)
lis = [x.split("</li>")[0] for x in sec.split("<li>")[1:]]
check("the done item's step reads Done", "Stage one" in lis[0] and "Done" in lis[0], lis[0])
check("the open item's step reads its live state and its mover", "Stage two" in lis[1] and "pstate" in lis[1] and "alpha-main" in lis[1] and "Done" not in lis[1], lis[1])
check("a step with no item is drawn plain", "Stage three" in lis[2] and "pstate" not in lis[2], lis[2])
check("an id that is no item is drawn plain", "Stage four" in lis[3] and "pstate" not in lis[3], lis[3])
check("a step with two items has a state for each", lis[4].count("pstate") >= 2 and "Done" not in lis[4].split("Dropped")[0] and "Dropped" in lis[4], lis[4])
check("the details of a step, the prose and the other sections are no steps", "a detail of stage two" not in sec and "in prose" not in sec and "another section" not in sec and "not a step" not in sec, sec)
# the live state follows the item, the page untouched
before = (T / "brain/projects/alpha.md").read_text()
item(7, status="completed", outcome="superseded", reason="replaced")
html2 = draw(); sec2 = html2.split('data-fold="project.plan"', 1)[1].split("</details>", 1)[0]
l2 = [x.split("</li>")[0] for x in sec2.split("<li>")[1:]]
check("closing the item changes its step at the next draw (superseded), the page file untouched", "Superseded" in l2[1] and (T / "brain/projects/alpha.md").read_text() == before, l2[1])
# a page with no plan draws no section
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA-STATE.\n\n<!-- timeline -->\n")
check("a page with no plan draws no Plan section", 'data-fold="project.plan"' not in draw())

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
