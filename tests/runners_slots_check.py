"""The test slots under the CI runners in a real browser, at 1280 and 390 px, light and dark: the table fits the width, its words differ from the background, and its
explanation stays closed until clicked and closes on a second click, a click outside or Esc. Made-up records, the page's own HTML, CSS and script; no network. Needs a
Chromium, so it runs in .github/workflows/browser.yml.

    tests/run-suite runners_slots_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="runnersslotsweb-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"),
                 ("fleet_names", f"{tmp}/session-names.tsv"), ("test_slots_dir", f"{tmp}/slots")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
toml, n = re.subn(r'(?m)^repos = \[\]', 'repos = ["example"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "brain/projects", "slots"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
sys.path.insert(0, STACK); logging.disable(logging.INFO)

from stackshot.fleet import testslots as F
from stackshot.web import slots as S
from stackshot.web.ui import render, runners as R2

now = time.time()
(T / "slots/totals.json").write_text(json.dumps({"test-host-a": {"slots": 12}, "test-vm": {"slots": 2, "kind": "test_vm", "on": "test-host-a"}}))
for i, (state, label) in enumerate((("running", "tests/run-suite board_demo"), ("running", "uv run pytest tests/test_a_rather_long_made_up_name_for_the_narrow_width.py"), ("waiting", "make test"))):
    (T / f"slots/r{i}.json").write_text(json.dumps({"session": f"made-up-builder-with-a-long-name-{i}", "label": label, "host": "test-host-a", "state": state,
                                                    "queued_at": now - 300, "started_at": now - 200, "pid": os.getpid()}))
S.receive("writer-box", F.reading(str(T / "slots"), time.time()))
page = R2.page_html(render.Board(str(T / "store")), {"ts": now, "runners": [{"box": "box-a", "repo": "example", "name": "box-a-example", "state": "idle", "reason": "", "kind": ""}], "errors": {}, "repos": ["example"], "switch": {}, "failed": []})

# a point of the window where a click lands on neither the explanation nor anything that acts (the open explanation may cover the table, and a phone's table has no head row)
OUTSIDE = """() => { for (let y = innerHeight - 3; y > 0; y -= 20) for (let x = innerWidth - 3; x > 0; x -= 20) {
  const e = document.elementFromPoint(x, y); if (e && !e.closest('.xp, a, button, summary, input, label, select')) return [x, y]; } }"""

fails = []
def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:600]}"))
    if not cond: fails.append(name)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("no playwright: run through tests/run-suite"); sys.exit(1)
(T / "page.html").write_text(page, encoding="utf-8")
with sync_playwright() as p:
    br = p.chromium.launch()
    for width in (1280, 390):
        for scheme in ("light", "dark"):
            at = f"{width} px {scheme}"
            ctx = br.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme, has_touch=width < 600)
            pg = ctx.new_page(); pg.goto((T / "page.html").as_uri())
            table = pg.locator("table.rslots"); table.wait_for()
            check(f"{at}: the slots are shown", "2 of 12 slots in use" in table.inner_text() and "1 waiting (longest" in table.inner_text(), table.inner_text())
            check(f"{at}: only the running runs have a row", table.locator("li.rn").count() == table.locator("li.rn.running").count() == 2 and "make test" not in table.inner_text(), table.inner_text())
            about = pg.locator("#xpb-runners-slots-host-test-vm"); said = pg.locator("#xp-runners-slots-host-test-vm")
            about.hover(); pg.wait_for_timeout(400)
            check(f"{at}: the host's explanation does not open on hover", not said.is_visible())
            (about.tap if width < 600 else about.click)()
            check(f"{at}: the host's explanation opens on a click and says what the record says", said.is_visible() and "used only for test runs, on test-host-a" in said.inner_text(), said.inner_text())
            pg.keyboard.press("Escape"); check(f"{at}: and closes on Esc", not said.is_visible())
            over = pg.evaluate("() => [...document.querySelectorAll('table.rslots, table.rslots *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > document.documentElement.clientWidth + 0.5; }).map(e => e.outerHTML.slice(0, 120))")
            check(f"{at}: nothing of the table runs past the width", not over, over)
            ink, paper = pg.evaluate("() => { const c = e => getComputedStyle(e).color; const bg = e => { for (; e; e = e.parentElement) { const b = getComputedStyle(e).backgroundColor; if (b !== 'rgba(0, 0, 0, 0)') return b; } return ''; }; const n = document.querySelector('table.rslots .rname'); return [c(n), bg(n)]; }")
            check(f"{at}: the words differ from the background", ink != paper, (ink, paper))
            button = pg.locator("#xpb-runners-slots"); tip = pg.locator("#xp-runners-slots")
            button.hover(); pg.wait_for_timeout(400)
            check(f"{at}: the explanation does not open on hover", not tip.is_visible())
            press = button.tap if width < 600 else button.click
            press(); check(f"{at}: opens on a click", tip.is_visible())
            press(); check(f"{at}: closes on a second click", not tip.is_visible())
            press(); pg.keyboard.press("Escape"); check(f"{at}: closes on Esc", not tip.is_visible())
            press(); x, y = pg.evaluate(OUTSIDE); (pg.touchscreen.tap if width < 600 else pg.mouse.click)(x, y); check(f"{at}: closes on a click outside", not tip.is_visible())
            shots = os.environ.get("RUNNERS_SLOTS_SHOTS")
            if shots: pathlib.Path(shots).mkdir(parents=True, exist_ok=True); pg.screenshot(path=f"{shots}/slots-{width}-{scheme}.png", full_page=True)
            ctx.close()
    br.close()
sys.exit(1 if fails else 0)
