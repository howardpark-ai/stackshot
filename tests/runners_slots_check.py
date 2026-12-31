"""The test runs on the runners page's machines table in a real browser, at 1280 and 390 px, light and dark: a tap on a line opens its runs, nothing passes the width, the words differ from the background, and a
line's popup stays closed until clicked and closes on a second click, a click outside or Esc; a finger that closed one on the name opens it again on the next tap of the line; at 390 px a line with a
state to act on is no taller than the others. Made-up records, the page's own HTML, CSS and script; no network. Needs a Chromium, so it runs in .github/workflows/browser.yml.

    tests/run-suite runners_slots_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="runnersslotsweb-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
for key, val in (("fleet_names", f"{tmp}/session-names.tsv"), ("test_slots_dir", f"{tmp}/slots")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^repos = \[\]', 'repos = ["example"]', toml); assert n == 1
toml, n = re.subn(r'(?m)^test_vm_hosts = \{\}', 'test_vm_hosts = { "test-host-a" = "test-machine" }', toml); assert n == 1
toml, n = re.subn(r'(?m)^boxes = \[.*\]', 'boxes = []', toml); assert n == 1      # no line for a machine that neither a runner nor a test run names
_env.write(tmp, toml, rulebook=False, timezone=None)
for d in ("store/a", "fleet/a", "brain/projects", "slots"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
sys.path.insert(0, STACK); logging.disable(logging.INFO)

from stackshot.fleet import testslots as F
from stackshot.web import slots as S
from stackshot.web.ui import render, runners as R2

now = time.time()
(T / "slots/test-host-a.total").write_text("12\n")
for i, (state, label) in enumerate((("running", "tests/run-suite board_demo"), ("running", "uv run pytest tests/test_a_rather_long_made_up_name_for_the_narrow_width.py"), ("waiting", "make test"))):
    (T / f"slots/r{i}.json").write_text(json.dumps({"session": f"made-up-builder-with-a-long-name-{i}", "label": label, "host": "test-host-a", "state": state,
                                                    "queued_at": now - 300, "started_at": now - 200, "pid": os.getpid()}))
S.receive("writer-box", F.reading(str(T / "slots"), time.time()))
draw = lambda: R2.page_html(render.Board(str(T / "store")), {"ts": now, "runners": [{"box": "box-a", "repo": "example", "name": "box-a-example", "state": "idle", "reason": "", "kind": ""}, {"box": "box-b", "repo": "example", "name": "box-b-example", "state": "offline", "reason": "offline for 12m", "kind": "fault"}], "errors": {}, "repos": ["example"], "switch": {b: {"ok": True, "mode": "on", "held": [], "gate": [], "since": 0.0} for b in ("box-a", "box-b")}, "failed": []})
page = draw()
S.reset(); S.receive("writer-box", {**F.reading(str(T / "slots"), time.time()), "at": time.time() - S.STALE_S - 60})      # its machine stopped reporting 4 minutes ago
old_page = draw()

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
(T / "old.html").write_text(old_page, encoding="utf-8")
with sync_playwright() as p:
    br = p.chromium.launch()
    for width in (1280, 390):
        for scheme in ("light", "dark"):
            at = f"{width} px {scheme}"
            ctx = br.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme, has_touch=width < 600)
            pg = ctx.new_page(); pg.goto((T / "page.html").as_uri())
            table = pg.locator("table.rtab"); table.wait_for()
            row = pg.locator("table.rtab tbody tr", has=pg.locator("#xpb-rm-test-machine")); opened = pg.locator("#xp-rm-test-machine"); name = pg.locator("#xpb-rm-test-machine")
            check(f"{at}: the line carries the counts and its runs are closed", "2 · 1 waiting" in row.inner_text() and not opened.is_visible(), row.inner_text())
            cell = row.locator("td").last
            press_line = cell.tap if width < 600 else cell.click
            press_line(); check(f"{at}: a tap on the line opens its runs", opened.is_visible() and "2 of 12 slots in use" in opened.inner_text() and "1 waiting" in opened.inner_text(), opened.inner_text() if opened.is_visible() else "")
            check(f"{at}: waiting runs are a count with the longest wait, not rows", opened.locator("li.rn").count() == 2 and "longest" in opened.inner_text() and "make test" not in opened.inner_text(), opened.inner_text())
            check(f"{at}: the test-only virtual machine is said", "virtual machine on test-machine" in opened.inner_text(), opened.inner_text())
            over = pg.evaluate("() => [...document.querySelectorAll('table.rtab, table.rtab *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > document.documentElement.clientWidth + 0.5; }).map(e => e.outerHTML.slice(0, 120))")
            check(f"{at}: nothing of the table or the opened line runs past the width", not over, over)
            ink, paper = pg.evaluate("() => { const c = e => getComputedStyle(e).color; const bg = e => { for (; e; e = e.parentElement) { const b = getComputedStyle(e).backgroundColor; if (b !== 'rgba(0, 0, 0, 0)') return b; } return ''; }; const n = document.querySelector('#xp-rm-test-machine .rname'); return [c(n), bg(n)]; }")
            check(f"{at}: the words differ from the background", ink != paper, (ink, paper))
            pg.keyboard.press("Escape"); check(f"{at}: Esc closes the line", not opened.is_visible())
            press = name.tap if width < 600 else name.click
            name.hover(); pg.wait_for_timeout(400)
            check(f"{at}: a line's popup does not open on hover", not opened.is_visible())
            press(); check(f"{at}: opens on a click of the name", opened.is_visible())
            press(); check(f"{at}: closes on a second click", not opened.is_visible())
            press_line(); pg.wait_for_timeout(200); check(f"{at}: the next tap elsewhere on the line opens it at once", opened.is_visible())
            pg.keyboard.press("Escape")
            press(); x, y = pg.evaluate(OUTSIDE); (pg.touchscreen.tap if width < 600 else pg.mouse.click)(x, y); check(f"{at}: closes on a click outside", not opened.is_visible())
            if width < 600:
                tall = pg.evaluate("() => [...document.querySelectorAll('table.rtab tbody tr')].map(r => Math.round(r.getBoundingClientRect().height))")
                check(f"{at}: every line, the one with a runner offline too, stays on one line", len(set(tall)) == 1 and pg.locator("table.rtab .rflag").count() == 1, tall)
            shots = os.environ.get("RUNNERS_SLOTS_SHOTS")
            if shots: pathlib.Path(shots).mkdir(parents=True, exist_ok=True); pg.screenshot(path=f"{shots}/slots-{width}-{scheme}.png", full_page=True)
            pg.goto((T / "old.html").as_uri()); table.wait_for()
            cells = row.locator("td").all_inner_texts()
            check(f"{at}: an old reading: a dash for the test runs, no old count", cells[-1] == "–" and "2 · 1" not in row.inner_text(), cells)
            check(f"{at}: ...and one line in sight says why", "stopped reporting test runs 4m ago" in pg.locator("p.rwhyno").inner_text(), pg.locator("#rn-body").inner_text()[:600])
            cell = row.locator("td").first      # not the last one: the line above the table moves a phone's last line down, where the floating button lies over its right end
            (cell.tap if width < 600 else cell.click)()
            check(f"{at}: ...and the opened line says who stopped reporting, with no run", opened.is_visible() and "Tests: not read since writer-box stopped reporting (4m ago)" in opened.inner_text() and opened.locator("li.rn").count() == 0, opened.inner_text() if opened.is_visible() else "")
            if shots: pg.screenshot(path=f"{shots}/slots-{width}-{scheme}-old-open.png", full_page=True); pg.keyboard.press("Escape"); pg.screenshot(path=f"{shots}/slots-{width}-{scheme}-old.png", full_page=True)
            ctx.close()
    br.close()
sys.exit(1 if fails else 0)
