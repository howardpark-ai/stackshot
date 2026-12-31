"""The CI runners page in a real browser while GitHub reads are held by the hourly cap, five minutes after the last good read: the figures stay at full strength, the
router variables keep their values and no error's text is on the page. A fake GitHub behind runners._open, a fixed clock, the page's own HTML and CSS (its script off);
no network. Needs a Chromium, so it runs in .github/workflows/browser.yml.

    tests/run-suite runners_hold_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import datetime as dt, io, json, logging, os, pathlib, re, sys, threading, time, urllib.error
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="runnershold-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
for key, val in (("fleet_names", f"{tmp}/session-names.tsv"), ("mode_file", f"{tmp}/ci/mode"), ("hold_file", f"{tmp}/ci/hold"), ("gate_file", f"{tmp}/ci/halted")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^repos = \[\]', 'repos = ["salamander", "stackshot"]', toml); assert n == 1
_env.write(tmp, toml, rulebook=False)
for d in ("store/a", "fleet/a", "brain/projects", "ci"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
sys.path.insert(0, STACK); logging.disable(logging.INFO)

from stackshot.core import ghbudget as GB
from stackshot.github import ghsync
from stackshot.web import runners as R
from stackshot.web.ui import render, runners as R2

T0 = float(int(time.time())); CLOCK = [T0]
R._now = lambda: CLOCK[0]; R2._now = R._now
R._cfg.CFG.setdefault("runners", {}).update(switch=False, route_var="HEAVY_RUNNER", owner="example-owner")
ghsync.token = lambda *a, **k: "fake-token"

def answer(path):
    if path.endswith("/runners?per_page=100&page=1"):
        name = "box-a-" + path.split("/")[3]
        return {"total_count": 1, "runners": [{"id": sum(map(ord, name)), "name": name, "status": "online", "busy": False, "labels": [{"name": "self-hosted"}]}]}
    if "/actions/variables/" in path: return {"value": '["self-hosted","heavy"]', "updated_at": dt.datetime.fromtimestamp(T0 - 900, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if "/actions/runs?" in path: return {"workflow_runs": []}
    if re.fullmatch(r"/repos/example-owner/\w+", path): return {"name": path.split("/")[3], "private": False, "owner": {"login": "example-owner", "type": "User"}}
    return {"usageItems": []}

class Resp(io.BytesIO):
    def __init__(self, body): super().__init__(body); self.headers = {}; self.status = 200

R._open = lambda req, timeout: Resp(json.dumps(answer(req.full_url.split("api.github.com", 1)[1])).encode())

def quiet(limit=10):                       # every background read a call started has ended
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit and any(t.name.startswith("runners-") for t in threading.enumerate()): time.sleep(0.01)

def read():                                # one refresh: the server's own schedule where it has one
    R.snapshot(force=True)
    if hasattr(R, "tick"): R.tick()
    quiet(); R.serve_live(); quiet()

read()
R._cfg.CFG.setdefault("github", {})["read_budget"] = 1; GB.note(GB.READ)      # the hourly cap is spent
CLOCK[0] = T0 + 300; read()
CLOCK[0] = T0 + 310
snap = R.serve_live(); quiet()
page = R2.page_html(render.Board(str(T / "store")), snap)

fails = []
def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:600]}"))
    if not cond: fails.append(name)

try:
    from playwright.sync_api import sync_playwright
    (T / "page.html").write_text(page, encoding="utf-8")
    with sync_playwright() as p:
        br = p.chromium.launch()
        for width in (1280, 390):
            pg = br.new_page(viewport={"width": width, "height": 900}, java_script_enabled=False)
            pg.set_content(page)
            opacity = pg.evaluate("() => { let op = 1; for (let n = document.getElementById('rn-body'); n && n.nodeType === 1; n = n.parentElement) op *= parseFloat(getComputedStyle(n).opacity); return op; }")
            text = pg.inner_text("#rn-body")
            check(f"{width} px: the figures read five minutes ago are at full strength", opacity == 1, opacity)
            check(f"{width} px: no error's text on the page", "hourly cap (" not in text and "GitHub error" not in text and "read failed" not in text, text)
            pg.close()
            # the runners of a machine are behind its line: a tap opens it (with the page's script, on a file of its own so that it has an address)
            ctx = br.new_context(viewport={"width": width, "height": 900}, has_touch=True); pg = ctx.new_page(); pg.goto((T / "page.html").as_uri())
            opened = pg.locator("#xp-rm-box-a")
            was = opened.is_visible(); pg.locator("#xpb-rm-box-a").tap()
            names = [n for n in ("box-a-salamander", "box-a-stackshot") if opened.get_by_text(n, exact=True).is_visible()]
            check(f"{width} px: both runners are shown in what a tap on the machine's line opens", not was and names == ["box-a-salamander", "box-a-stackshot"], (was, names))
            ctx.close()
        br.close()
except ImportError:
    print("no playwright: run through tests/run-suite"); sys.exit(1)
sys.exit(1 if fails else 0)
