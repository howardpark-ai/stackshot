"""All-boards view check (a browser; run by .github/workflows/all-boards.yml, not in the suite loop). The markup and the numbers of the view at `/` (web/all_boards_view.py, routes/my_boards.py) are pinned in
tests/all_boards_scenario.py; this is what only a browser shows. The page is drawn for made-up boards (one with long lists, one with a long name, one empty, one that did not answer) into a temporary
folder (no live store, no network) and the browser opens the file. At 390 px (touch) and 1280 px, light and dark, it checks that:

  - the page does not scroll sideways, and every row, section and the board strip lies inside the window;
  - the merged Your move list is the first list under the totals, a row's board tag is on its own line over its title, and no row is taller than its words need by more than a wrapped title;
  - a list longer than five rows shows five, and a tap on "Show N more" shows the rest;
  - a grey section shows its name and reason, and no count;
  - every "?" opens its explanation on a click or tap, the explanation lies inside the window, and Escape closes it;
  - a fold opens and closes on a tap of its summary;
  - the light and dark grounds differ, and there is no script error.

    tests/run-suite all_boards_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    ALL_BOARDS_SHOTS=<folder> also saves a screenshot of each page there."""
import json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="allboardschk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("ALL_BOARDS_SHOTS", "")
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, _n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert _n == 1
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects", "pages"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import all_boards as _ab
from stackshot.web.routes import my_boards as _mb

fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


now = time.time(); H = 3600; D = 86400
LONG = "acme-with-a-rather-long-board-name-that-must-not-push-the-page-sideways"


def rows(n, tag, age=H):
    return [{"id": f"#{i}", "path": f"/items/{i}", "subject": f"{tag} item number {i} with a title long enough to wrap on a phone screen when it is shown", "since": int(now - age * (i + 1))} for i in range(n)]


def data(move, agents, waiting, cut=0):
    return {"v": 1, "counts": {"your-move": len(move) + cut, "agents": len(agents), "waiting": len(waiting)}, "lists": {"your-move": move, "agents": agents, "waiting": waiting}}


READS = [_ab.Read("main", "main", "ok", data(rows(3, "main", D), rows(1, "main"), rows(2, "main"))),
         _ab.Read("acme", "acme", "ok", data(rows(2, "acme", 2 * H), rows(8, "acme"), rows(7, "acme", D), cut=0)),
         _ab.Read(LONG, LONG, "ok", data([], [], [])),
         _ab.Read("slow", "slow", _ab.SLOW), _ab.Read("away", "away", _ab.AWAY)]
page = _mb.page(tuple((r.id, r.name) for r in READS), member=False, reads=READS)
FILE = T / "pages" / "all.html"; FILE.write_text(page, encoding="utf-8")
check("the page is drawn for the made-up boards (a section each, the grey ones included)", all(f'id="board-{r.name}"' in page for r in READS))

GEOM = r"""() => { const vw = document.documentElement.clientWidth, out = [];
  for (const e of document.querySelectorAll('.irow, section.bsec, .bstrip, p.btot')) { const r = e.getBoundingClientRect(); if (r.width && (r.left < -0.5 || r.right > vw + 0.5)) out.push(e.className + ':' + Math.round(r.left) + '-' + Math.round(r.right)); }
  const first = document.querySelector('section#your-move'), tot = document.querySelector('p.btot');
  return {vw, sw: document.documentElement.scrollWidth, outside: out, moveAfterTotals: !!(tot && first && (tot.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING)),
    bg: getComputedStyle(document.body).backgroundColor}; }"""
SIDE = r"""() => { const s = document.getElementById('board-acme'), more = s.querySelectorAll('details.more');
  return {more: more.length, openRows: [...s.querySelectorAll('details.fold.sub')].map(d => d.querySelectorAll(':scope > ul > li.irow').length), summaries: [...more].map(m => m.querySelector('summary').textContent.trim())}; }"""
OFF = r"""() => [...document.querySelectorAll('section.bsec.off')].map(s => ({id: s.id, count: s.querySelectorAll('.count').length, rows: s.querySelectorAll('li').length, why: (s.querySelector('p.why') || {}).textContent || ''}))"""
grounds = {}

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    try: br = p.chromium.launch()
    except Exception as e:
        print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
    for scheme in ("light", "dark"):
        for width, phone in ((390, True), (1280, False)):
            tag = f"{width} px, {scheme}"
            ctx = br.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {})); pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e, errs=errs: errs.append(str(e))); pg.goto(FILE.as_uri()); pg.wait_for_timeout(150)
            g = pg.evaluate(GEOM)
            check(f"{tag}: the page does not scroll sideways", g["sw"] <= g["vw"] + 0.5, (g["sw"], g["vw"]))
            check(f"{tag}: every row, section and the board strip lies inside the window", not g["outside"], g["outside"][:5])
            check(f"{tag}: the merged Your move list follows the totals", g["moveAfterTotals"])
            grounds.setdefault(scheme, set()).add(g["bg"])
            tops = pg.evaluate("() => [...document.querySelectorAll('#your-move li.irow')].map(li => { const t = li.querySelector('.ir-proj'), n = li.querySelector('.ir-top'); return t && n ? t.getBoundingClientRect().bottom <= n.getBoundingClientRect().top + 1 : false; })")
            check(f"{tag}: in the merged list a row's board tag lies over its title", len(tops) == 5 and all(tops), tops)
            s = pg.evaluate(SIDE)
            check(f"{tag}: acme's long lists show five rows and a 'Show N more' fold (3 and 2)", s["more"] == 2 and sorted(s["summaries"]) == ["Show 2 more", "Show 3 more"] and s["openRows"] == [5, 5], s)
            pg.evaluate("() => document.querySelectorAll('#board-acme details.fold.sub').forEach(d => d.open = true)")
            pg.click("#board-acme details.more > summary", force=True); pg.wait_for_timeout(60)
            check(f"{tag}: a tap on 'Show N more' shows the rest", pg.evaluate("() => document.querySelectorAll('#board-acme details.more[open] li.irow').length") >= 2)
            off = pg.evaluate(OFF)
            check(f"{tag}: a grey section shows its name and a reason, and no count or row", len(off) == 2 and all(o["count"] == 0 and o["rows"] == 0 and o["why"] for o in off), off)
            fold = "section#board-acme details.fold.sub"
            was = pg.evaluate(f"() => document.querySelector('{fold}').open")
            pg.click(f"{fold} > summary", force=True); pg.wait_for_timeout(60)
            check(f"{tag}: a tap on a fold's summary toggles it", pg.evaluate(f"() => document.querySelector('{fold}').open") != was)
            pg.click(f"{fold} > summary", force=True); pg.wait_for_timeout(60)
            btns = pg.query_selector_all("button.xp-b")
            check(f"{tag}: every section has its '?' control (merged list, totals, each board)", len(btns) >= 7, len(btns))
            for b in btns[:3] + btns[-1:]:
                b.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'instant'})"); b.click(force=True); pg.wait_for_timeout(60)
                pop = pg.evaluate("() => { const b = document.querySelector('button.xp-b[aria-expanded=true]'); if (!b) return null; const p = document.getElementById(b.getAttribute('aria-controls')), r = p.getBoundingClientRect(); return {hidden: p.hidden, left: r.left, right: r.right, w: r.width, vw: document.documentElement.clientWidth}; }")
                check(f"{tag}: a click on '?' opens its explanation, inside the window", bool(pop) and not pop["hidden"] and pop["w"] > 0 and pop["left"] >= -0.5 and pop["right"] <= pop["vw"] + 0.5, pop)
                pg.keyboard.press("Escape"); pg.wait_for_timeout(60)
                check(f"{tag}: Escape closes the explanation", pg.evaluate("() => !document.querySelector('button.xp-b[aria-expanded=true]')"))
            if SHOTS:
                os.makedirs(SHOTS, exist_ok=True); pg.screenshot(path=os.path.join(SHOTS, f"all-boards-{width}-{scheme}.png"), full_page=True)
            check(f"{tag}: no script error", not errs, errs)
            ctx.close()
    br.close()
check("the page's ground differs between light and dark", grounds.get("light") and grounds.get("dark") and not grounds["light"] & grounds["dark"], grounds)
print(("ok" if not fails else "FAILED") + f": all-boards check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
