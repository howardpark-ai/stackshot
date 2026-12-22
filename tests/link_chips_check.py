"""Link-chips check (a browser; run by .github/workflows/browser.yml (the light-checks job), not in the suite loop). tests/item_marks_scenario.py pins what the pages say and tests/answer_frame_check.py draws the answer frame;
this is what only a browser shows for the other three places a decision's reference links (`metadata.links`) are drawn beside its ask: the home row, the item page and the side panel the home opens on a
title. It starts the REAL server (tests/_link_chips.py: the real app, a temporary config and store, no network beyond this machine) with one person signed in by the board's own cookie and two open decisions:
`a1` with five links (the most the field takes, one label near the longest), `a2` an old card with none. At 390 px (touch) and 1280 px, light and dark, on each of the three places it checks that:

  - `a1` shows one chip per link, in the stored order, in one block beside the ask, each an outside link to its address (a new tab) with its label; the chips are visible, read at 4.5 : 1 or better, are
    at least 24 px high and lie inside the window (inside the panel, for the panel)
  - no chip runs past the right edge of the block that holds it, and none cuts off its own text
  - each chip is what a click reaches (nothing covers its middle), and a click opens exactly its address in a new tab and leaves the page where it was
  - the page does not scroll sideways
  - `a2` still shows its ask and has no chip and no empty block for them (no `.reflinks`, no `.breflinks`), so an old card is drawn as before
  - the page throws no script error

    tests/run-suite link_chips_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    LINK_CHIPS_SHOTS=<folder> saves a screenshot of each place there: <place>-<width>-<theme>.png"""
import os, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _link_chips as LC

SHOTS = os.environ.get("LINK_CHIPS_SHOTS", "")
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""), flush=True)


# each chip under `root`: text, link, size, where it sits against the window (and the panel), what a click on its middle reaches, and the contrast of its text with what is behind it
CHIPS = r"""(root) => {
  const lum = c => { const v = c.match(/[\d.]+/g).slice(0, 3).map(x => { x = +x / 255; return x <= .03928 ? x / 12.92 : Math.pow((x + .055) / 1.055, 2.4) }); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2] };
  const bgOf = el => { for (let e = el; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor, m = c.match(/[\d.]+/g); if (m && (m.length < 4 || +m[3] > 0)) return c } return 'rgb(255,255,255)' };
  const box = document.querySelector(root), out = [];
  for (const a of box ? box.querySelectorAll('a.reflink') : []) {
    a.scrollIntoView({block: 'center', inline: 'nearest'});
    const r = a.getBoundingClientRect(), f = lum(getComputedStyle(a).color), b = lum(bgOf(a)), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    const st = getComputedStyle(a), edge = a.closest('dd, p, div, li').getBoundingClientRect().right;
    out.push({text: a.textContent, href: a.getAttribute('href'), target: a.target, h: Math.round(r.height), w: Math.round(r.width), left: Math.round(r.left), right: Math.round(r.right), edge: Math.round(edge), cut: a.scrollWidth > a.clientWidth || a.scrollHeight > a.clientHeight,
              shown: a.checkVisibility() && st.visibility === 'visible' && r.width > 0 && r.height > 0, reached: !!hit && (hit === a || a.contains(hit)), ratio: (Math.max(f, b) + .05) / (Math.min(f, b) + .05),
              blocks: new Set([...box.querySelectorAll('.reflinks')].filter(x => x.contains(a))).size});
  }
  return out;
}"""
# what is drawn for the links where there are none: blocks of the chips, empty or not
BLOCKS = "(root) => { const b = document.querySelector(root); return b ? b.querySelectorAll('.reflinks, .breflinks, a.reflink').length : -1 }"
ASKED = "(root) => { const b = document.querySelector(root); return b ? b.innerText : null }"
SIDEWAYS = "() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})"
BG = "() => getComputedStyle(document.body).backgroundColor"

env = LC.start()
try:
    from playwright.sync_api import sync_playwright
    WANT = [(x["label"] + " ↗", x["url"], "_blank") for x in LC.LINKS]
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); os._exit(1)
        if SHOTS: os.makedirs(SHOTS, exist_ok=True)
        grounds = {}
        for scheme in ("light", "dark"):
            for width, phone in ((1280, False), (390, True)):
                ctx = br.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {}))
                ctx.add_cookies([env.cookie()])
                # no network but the loopback: a chip's address answers a small page of its own, which shows what the click opened
                ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(env.base) else
                          route.fulfill(status=200, content_type="text/html", body="<!doctype html><title>outside</title>") if route.request.resource_type == "document" else route.abort())
                errs = []

                def page(path):
                    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(f"{path}: {e}"))
                    resp = pg.goto(env.base + path, wait_until="load"); pg.wait_for_timeout(600)
                    return pg, resp

                def open_panel(item):
                    pg, resp = page("/")
                    pg.click(f"li#task-a-{item[1:]} a.ir-link"); pg.wait_for_selector("#brief:not([hidden]) #brief-main .bitem", timeout=10000); pg.wait_for_timeout(600)
                    return pg, resp

                places = (("home row", lambda item: page("/"), lambda item: f"li#task-a-{item[1:]}"),
                          ("item page", lambda item: page(f"/items/{item}"), lambda item: "main"),
                          ("side panel", lambda item: open_panel(item), lambda item: "#brief #brief-main"))
                for place, opener, scope in places:
                    tag = f"{place}, {width} px, {scheme}"
                    # ---- the card with links
                    pg, resp = opener(LC.WITH); root = scope(LC.WITH)
                    check(f"{tag}: the page answers", resp is not None and resp.status == 200, resp.status if resp else None)
                    grounds.setdefault(scheme, set()).add(pg.evaluate(BG))
                    got = pg.evaluate(CHIPS, root)
                    check(f"{tag}: one chip per link, in the stored order, each an outside link with its label", [(c["text"], c["href"], c["target"]) for c in got] == WANT, got)
                    check(f"{tag}: the chips sit in one block", bool(got) and all(c["blocks"] == 1 for c in got), got)
                    check(f"{tag}: every chip is shown, reads at 4.5:1 or better and is a tap target of at least 24 px", bool(got) and all(c["shown"] and c["ratio"] >= 4.5 and c["h"] >= 24 for c in got), got)
                    inner_w = pg.evaluate("() => { const b = document.querySelector('#brief'); return b && !b.hidden ? Math.round(b.getBoundingClientRect().left) : 0 }") if place == "side panel" else 0
                    check(f"{tag}: every chip lies inside the window{' and the panel' if inner_w else ''}", bool(got) and all(max(0, inner_w) <= c["left"] and c["right"] <= width for c in got), (inner_w, got))
                    check(f"{tag}: no chip runs past its box or cuts off its text", bool(got) and all(c["right"] <= c["edge"] and not c["cut"] for c in got), got)
                    check(f"{tag}: a click on the middle of each chip reaches it", bool(got) and all(c["reached"] for c in got), got)
                    s = pg.evaluate(SIDEWAYS)
                    check(f"{tag}: no sideways scroll", s["sw"] <= s["cw"], s)
                    if SHOTS:
                        pg.screenshot(path=os.path.join(SHOTS, f"{place.replace(' ', '-')}-{width}-{scheme}.png"), full_page=(place != "side panel"))
                    here = pg.url
                    for i, link in enumerate(LC.LINKS):
                        try:
                            with pg.expect_popup(timeout=5000) as pop:
                                pg.locator(f"{root} a.reflink").nth(i).click()
                            opened = pop.value; opened.wait_for_load_state(); url = opened.url; opened.close()
                        except Exception as e:
                            url = f"no tab: {str(e).splitlines()[0][:160]}"
                        check(f"{tag}: a click on chip {i + 1} ({link['label'][:20]}) opens its address in a new tab", url == link["url"], url)
                    check(f"{tag}: the clicks left the page where it was", pg.url == here and not pg.is_closed(), pg.url)
                    pg.close()
                    # ---- the old card without links
                    pg, resp = opener(LC.WITHOUT); root = scope(LC.WITHOUT)
                    check(f"{tag}, no links: the page answers", resp is not None and resp.status == 200, resp.status if resp else None)
                    ask = pg.evaluate(ASKED, root)
                    check(f"{tag}, no links: the ask is still drawn", ask is not None and "ship the copy" in ask, ask)
                    check(f"{tag}, no links: no chip and no empty block for the links", pg.evaluate(BLOCKS, root) == 0, pg.evaluate(BLOCKS, root))
                    s = pg.evaluate(SIDEWAYS)
                    check(f"{tag}, no links: no sideways scroll", s["sw"] <= s["cw"], s)
                    if SHOTS:
                        pg.screenshot(path=os.path.join(SHOTS, f"{place.replace(' ', '-')}-no-links-{width}-{scheme}.png"), full_page=(place != "side panel"))
                    pg.close()
                check(f"{width} px, {scheme}: no script error on any page", errs == [], errs)
                ctx.close()
        check("the light and the dark pages are painted differently", not (grounds["light"] & grounds["dark"]), grounds)
        br.close()
finally:
    env.stop()
print(("ok" if not fails else "FAILED") + f": link chips check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
