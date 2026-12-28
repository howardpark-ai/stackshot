"""The CI runners page in a real browser. The line that says where the heavy jobs run and the router variables table come from one read: with the variable changed between two
reads they still agree, and both say when it was read. Each decision-to-live card has a graph of the daily median of 14 days (a day with no item is a gap) and says
whether its figure is above or below the 7-day median; a tap on a day shows that day's figures; the merged and completed graphs sit side by side, stacked on a phone; nothing scrolls sideways at 390 px, light or dark. A fake GitHub behind
runners._open, a fixed clock, a decision-to-live record written here; no network. Needs a Chromium, so it runs in .github/workflows/browser.yml.

    tests/run-suite runners_graph_check     -> exit 0 / 1; RUNNERS_GRAPH_SHOTS=<folder> keeps screenshots
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import base64, datetime as dt, io, json, logging, os, pathlib, re, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="runnersgraph-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Seoul"),
                 ("fleet_names", f"{tmp}/session-names.tsv"), ("mode_file", f"{tmp}/ci/mode"), ("hold_file", f"{tmp}/ci/hold"), ("gate_file", f"{tmp}/ci/halted")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^repos = \[\]', 'repos = ["salamander", "stackshot"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "brain/projects", "ci", "state"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
sys.path.insert(0, STACK); logging.disable(logging.INFO)

from stackshot.github import ghsync
from stackshot.service import decision_figure as F, decision_time as D
from stackshot.web import runners as R
from stackshot.web.ui import render, runners as R2

SEOUL = dt.timezone(dt.timedelta(hours=9))
T0 = dt.datetime(2026, 12, 20, 18, 0, tzinfo=SEOUL).timestamp(); CLOCK = [T0]
R._now = lambda: CLOCK[0]; R2._now = R._now
R._cfg.CFG.setdefault("runners", {}).update(switch=False, route_var="HEAVY_RUNNER", owner="example-owner")
ghsync.token = lambda *a, **k: "fake-token"
HEAVY = ['["self-hosted","heavy"]']

def answer(path):
    if path.endswith("/runners?per_page=100&page=1"):
        name = "box-a-" + path.split("/")[3]
        return {"total_count": 1, "runners": [{"id": sum(map(ord, name)), "name": name, "status": "online", "busy": False, "labels": [{"name": "self-hosted"}]}]}
    if "/actions/variables/" in path:
        value = HEAVY[0] if path.endswith("/HEAVY_RUNNER") else '["runner-a"]'
        return {"value": value, "updated_at": dt.datetime.fromtimestamp(T0 - 900, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if "/actions/runs?" in path: return {"workflow_runs": []}
    if re.fullmatch(r"/repos/example-owner/\w+", path): return {"name": path.split("/")[3], "private": False, "owner": {"login": "example-owner", "type": "User"}}
    return {"usageItems": []}

class Resp(io.BytesIO):
    def __init__(self, body): super().__init__(body); self.headers = {}; self.status = 200

R._open = lambda req, timeout: Resp(json.dumps(answer(req.full_url.split("api.github.com", 1)[1])).encode())

def quiet(limit=10):                       # every background read a call started has ended
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit and any(t.name.startswith("runners-") for t in threading.enumerate()): time.sleep(0.01)

# the runners are read, the variable is changed, the variables are read a minute later
R.snapshot(force=True); quiet()
HEAVY[0] = '["ubuntu-latest"]'; CLOCK[0] = T0 + 60
R.vars_live(); R.serve_live(); quiet()

# 14 days of items: minutes per day ago (today is 0); 5 and 6 days ago have none, 9 days ago one very slow one
MINUTES = {0: [120, 130, 140], 1: [200, 220, 240], 2: [180], 3: [90, 100, 110], 4: [150, 160, 170], 7: [210, 230, 250], 8: [190, 200, 205], 9: [2000],
           10: [100, 120, 140], 11: [130, 135, 150], 12: [160, 170, 180], 13: [110, 115, 125]}
items = [{"repos": {f"o/{repo}": m * scale}, "merged_repos": [], "completed": T0 - ago * 86400 - 3600} for repo, scale in (("salamander", 1), ("stackshot", 2))
         for ago, xs in MINUTES.items() for m in xs]
boards = [{"config": "", "board": "main", "items": items, "left_out": 0, "recent_left_out": 0, "open": {"n": 1, "median_text": "1h", "oldest_text": "2h"}}]
F.path().parent.mkdir(parents=True, exist_ok=True)
F.path().write_text(json.dumps({"generated": T0, "days": 14, "boards": boards, "unreadable": [], "per_day": {}, "merged": {}, "daily_merged": {"salamander": [40] * 13 + [3], "stackshot": [60] * 13 + [4]}, **D.combine(boards, [], {})}), encoding="utf-8")
viewer = next(email for person in F._members.members() for email in person.emails)
page = R2.page_html(render.Board(str(T / "store")), R.serve_live(), viewer=viewer); quiet()

fails = []
def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:600]}"))
    if not cond: fails.append(name)

# whether the pixel inside a mark's triangle (the middle, 60% down) is the graph's accent colour: a mark the styles hollow out or cut away is the card's colour there
INKED = """async ([png, want]) => { const im = new Image(); im.src = "data:image/png;base64," + png; await im.decode();
  const c = document.createElement("canvas"); c.width = im.width; c.height = im.height; const x = c.getContext("2d"); x.drawImage(im, 0, 0);
  const got = [...x.getImageData(Math.floor(im.width / 2), Math.floor(im.height * 0.6), 1, 1).data].slice(0, 3);
  return {drawn: want.match(/\\d+/g).slice(0, 3).every((v, i) => Math.abs(v - got[i]) < 48), got: got.join(), want}; }"""

shots = os.environ.get("RUNNERS_GRAPH_SHOTS")
if shots: os.makedirs(shots, exist_ok=True)
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br = p.chromium.launch()
        for width, scheme in ((1280, "light"), (1280, "dark"), (390, "light"), (390, "dark")):
            at = f"{width} px {scheme}"
            ctx = br.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme, has_touch=width < 600)
            pg = ctx.new_page()
            pg.set_content(page)
            line = " ".join(pg.locator("#rn-body .rroute").all_inner_texts())
            body = pg.inner_text("#rn-body")
            check(f"{at}: the line and the variables table say the same value of the heavy jobs' variable",
                  "ubuntu-latest" in line and "self-hosted, heavy" not in line and "ubuntu-latest" in body, line)
            check(f"{at}: the line says when the variable was read", bool(re.search(r"\bread \d\d:\d\d", line)), line)
            graphs = pg.locator(".dcards:not(.dpace) .dg")
            check(f"{at}: each card has a graph of 14 days", graphs.count() == 2 and all(graphs.nth(i).locator(".dgc > div").count() == 14 for i in range(graphs.count())), graphs.count())
            if graphs.count() == 2:
                dots = pg.evaluate("() => [...document.querySelectorAll('.dcards:not(.dpace) .dgc')].map(c => [...c.children].map(d => d.querySelector('i') ? 1 : 0).join(''))")
                check(f"{at}: the two days with no item are gaps (no dot), the other twelve have one", dots == ["11111110011111"] * 2, dots)
                sizes = pg.evaluate("() => [...document.querySelectorAll('.dcards:not(.dpace) .dgp')].map(e => [e.getBoundingClientRect().width, e.getBoundingClientRect().height])")
                check(f"{at}: the graphs are drawn at a readable size", all(w >= 200 and h >= 30 for w, h in sizes), sizes)
                marks = pg.locator(".dcards:not(.dpace) .dgc i.clip")
                accent = pg.evaluate("() => getComputedStyle(document.querySelector('.dgp path')).stroke")
                seen = [pg.evaluate(INKED, [base64.b64encode(marks.nth(i).screenshot(style=".dgp svg{visibility:hidden}")).decode(), accent]) for i in range(marks.count())]      # the line hidden: it ends inside the mark
                check(f"{at}: the day above the graph's top, with fewer than 3 items, still shows its triangle", len(seen) == 2 and all(m["drawn"] for m in seen), seen)
                day = pg.locator(".dcards:not(.dpace) .dgc > div").nth(13)
                day.tap() if width < 600 else day.click()
                tips = pg.locator(".xt-pop").all_inner_texts()
                check(f"{at}: a tap on a day shows its date, median and number of items", len(tips) == 1 and tips[0].startswith("12/20 · 2h") and tips[0].endswith("3 items"), tips)
            compare = pg.locator(".dcards:not(.dpace) .dvs").all_inner_texts()
            check(f"{at}: each card says how its figure compares with the 7-day median", len(compare) == 2 and all("7-day median" in c for c in compare), compare)
            boxes = pg.evaluate("() => [...document.querySelectorAll('.dpace .rcard')].map(e => { const r = e.getBoundingClientRect(), g = e.querySelector('.dgp').getBoundingClientRect(); return [r.left, r.top, g.width, g.height, e.querySelectorAll('.dgc > div').length]; })")
            check(f"{at}: the merged and completed graphs, 14 days each, at a readable size", len(boxes) == 2 and all(w >= 200 and h >= 30 and n == 14 for _, _, w, h, n in boxes), boxes)
            check(f"{at}: side by side on a wide window, stacked on a phone", len(boxes) == 2 and ((boxes[0][1] == boxes[1][1] and boxes[0][0] < boxes[1][0]) if width > 600 else boxes[0][1] < boxes[1][1]), boxes)
            over = pg.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            check(f"{at}: nothing scrolls sideways", over <= 0, over)
            if shots: pg.screenshot(path=os.path.join(shots, f"runners-{width}-{scheme}.png"), full_page=True)
            ctx.close()
        br.close()
except ImportError:
    print("no playwright: run through tests/run-suite"); sys.exit(1)
sys.exit(1 if fails else 0)
