"""Board-home look check (a browser; run by .github/workflows/browser.yml, not in the suite loop). tests/all_boards_check.py draws the page from a stub (rows put in by hand, a text-replaced board) and asserts geometry;
this one starts the REAL server (tests/_home_look.py: the real app, a members file with two named boards, a person on both and one on a single board, several items on each, Korean on from a small locale folder of its
own) and holds what a browser really draws to a fixed list of rules (tests/_home_look_rules.py, proved on known-bad pages by tests/home_look_rules_scenario.py):

  empty-region     no empty visible block (an element with no text, no media and nothing painted that takes room, as an empty `div.bnote` did), and no block with children and words that renders with no size
  repeated-text    no two adjacent blocks with the same words (a stats line twice under `all`), no `harbor#harbor#231`
  setting-agrees   the title is `stackshot: <one email>` with no board name or tag, nothing else in the header marks a board (a menu check)
  untranslated     with Korean on, no control, menu row or label is still the English text of a key the Korean file has
  link-resolves    every link of the header, the chips and the cards, and the bare form of a board's address (`/harbor`), leads to a page
  accent-fill      the Done chips are painted with the orange accent, not clear, not the page's ground, their label reads at 4.5 : 1, in the light and the dark palette

The rules run on the page the browser holds after its scripts ran (`page.content()`, the board's menu opened), at 1280 and 390 px, light and dark, for `/`, `/?board=harbor,sidekick`, `/harbor/`, the bare `/harbor`, and a person
on one board at `/` and `/harbor/`. A failure prints `FAIL <rendering>: [rule] <element> (<path>): <what>`. Only the other board's address (`/sidekick/...`, the edge's route to another server) and the fonts' network address are stood in for:
the other board's rows come from a loopback stand-in that answers the read the real board answers.

    tests/run-suite home_look_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    HOME_LOOK_SHOTS=<folder> saves a screenshot of each rendering there: home-<scope>-<width>-<theme>.png"""
import os, sys, urllib.parse

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _home_look as HL
import _home_look_rules as R

SHOTS = os.environ.get("HOME_LOOK_SHOTS", "")
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""), flush=True)


def report(tag, problems):
    """Each problem is its own FAIL line, which starts with the rule's name and names the element."""
    ran.append(tag)
    for p in problems:
        fails.append(tag); print(f"FAIL {tag}: {p}", flush=True)


# the blocks a person sees that could be empty: measured in the browser, after the page's scripts ran
LAYOUT = r"""() => {
  const main = document.querySelector('main'), out = [], TAGS = new Set(['DIV', 'P', 'SECTION', 'NAV', 'HEADER', 'UL', 'OL', 'ASIDE', 'FORM', 'DETAILS']);
  const path = e => { const o = []; for (let n = e; n && n !== document.body && o.length < 4; n = n.parentElement) o.push(n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (n.classList.length ? '.' + [...n.classList].join('.') : '')); return o.reverse().join(' > '); };
  const clear = c => /^rgba\(.*,\s*0\)$/.test(c) || c === 'transparent';
  const content = (e, w) => { const c = getComputedStyle(e, w).content; return c && c !== 'none' && c !== 'normal' && c !== '""' && c !== "''"; };
  for (const e of main ? main.querySelectorAll('*') : []) {
    if (!TAGS.has(e.tagName) || !e.checkVisibility()) continue;
    const s = getComputedStyle(e);
    if (!['static', 'relative', 'sticky'].includes(s.position) || s.display === 'contents' || s.display === 'none') continue;
    const r = e.getBoundingClientRect(), text = (e.innerText || '').trim(), media = !!e.querySelector('svg,img,input,textarea,select,button,canvas,hr,video,iframe,progress,meter');
    const painted = !clear(s.backgroundColor) || s.backgroundImage !== 'none' || ['Top', 'Right', 'Bottom', 'Left'].some(k => parseFloat(s['border' + k + 'Width']) > 0 && s['border' + k + 'Style'] !== 'none') || s.boxShadow !== 'none' || content(e, '::before') || content(e, '::after');
    const kids = e.children.length, mv = (parseFloat(s.marginTop) || 0) + (parseFloat(s.marginBottom) || 0);
    if (kids === 0 || text || media) out.push({tag: e.tagName.toLowerCase(), cls: [...e.classList].join(' '), path: path(e), text, kids, w: r.width, h: r.height, mv, painted, media, overflow: s.overflow});
  }
  return out.filter(x => x.kids === 0 || x.overflow === 'visible');
}"""
DONE = r"""() => {
  const clear = c => /^rgba\(.*,\s*0\)$/.test(c) || c === 'transparent';
  let ground = ''; for (const e of [document.body, document.documentElement]) { const c = getComputedStyle(e).backgroundColor; if (!clear(c)) { ground = c; break; } }
  return [...document.querySelectorAll('button.b.done')].map(b => { const c = getComputedStyle(b); return {who: 'button.b.done in ' + (b.closest('section.bsec') || {id: 'page'}).id, bg: c.backgroundColor, fg: c.color, ground, disabled: b.disabled}; });
}"""
HEADERS = {**HL.NAV}

env = HL.start()
try:
    from playwright.sync_api import sync_playwright
    ENGLISH = HL.english()
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); os._exit(1)
        api = {who: p.request.new_context(base_url=env.base, extra_http_headers={"Cookie": f"{env.cookie(who)['name']}={env.cookie(who)['value']}", **HEADERS}) for who in (HL.ADA, HL.DEE)}

        def fetcher(who):
            def f(href):
                if HL.edge(href):
                    return 200      # the edge's route: another server answers it, which this check stands in for
                cur = href
                for _ in range(6):      # the request's own redirect following raises on a one-hop redirect here, so follow by hand: at most 5 hops
                    r = api[who].get(cur, max_redirects=0)
                    loc = r.headers.get("location")
                    if r.status not in (301, 302, 303, 307, 308) or not loc:
                        return r.status
                    cur = urllib.parse.urljoin(env.base + cur, loc)
                    if cur.startswith(env.base): cur = cur[len(env.base):]
                return "too many redirects"
            return f
        local = lambda h: h.startswith("/") and not h.startswith("//")
        if SHOTS: os.makedirs(SHOTS, exist_ok=True)
        for scheme in ("light", "dark"):
            for width, phone in ((1280, False), (390, True)):
                for scope, who, path, named in HL.SCOPES:
                    if scope == "one": continue      # `/?board=harbor` is the page the "board", "bare" and "solo-board" addresses redirect to: one run holds it, under "board"
                    tag = f"{scope} ({path}), {width} px, {scheme}"
                    ctx = br.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {}))
                    ctx.add_cookies([env.cookie(who)])
                    ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(env.base) else route.abort())      # no network but the loopback
                    pg = ctx.new_page(); errs = []
                    pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                    resp = pg.goto(env.base + path, wait_until="load"); pg.wait_for_timeout(700)
                    check(f"{tag}: the address answers a page", resp is not None and resp.status == 200 and "<title>" in pg.content(), resp.status if resp else None)
                    root = R.parse(pg.content())
                    report(f"{tag}", R.empty_regions(root) + R.empty_by_layout(pg.evaluate(LAYOUT)))
                    report(f"{tag}", R.repeated_text(root))
                    report(f"{tag}", R.settings_agree(root, named))
                    report(f"{tag}", R.untranslated(root, ENGLISH, HL.other_board_section))
                    report(f"{tag}", R.links_resolve(R.with_bare(R.header_links(root)), fetcher(who), local))
                    chips = pg.evaluate(DONE)
                    if chips or who == HL.ADA: report(f"{tag}", R.accent_fills(chips, scheme))      # the person on one board has no step of their own, so no Done chip: nothing to hold
                    check(f"{tag}: no script error", not errs, errs)
                    if SHOTS:
                        pg.evaluate("() => window.scrollTo(0, 0)")
                        pg.screenshot(path=os.path.join(SHOTS, f"home-{scope}-{width}-{scheme}.png"), full_page=True)
                    ctx.close()
        # The Last activity row of an On agent item whose confirm is newer than its last progress (item a8: "Confirmed <time>" after the row's own words, in English and in Korean). The home draws On agent closed and the
        # item's own page (`/items/a8?board=harbor`: the `/<board>/items/a8` address opens the side panel, whose brief has no such row) has it in `.istat`, so each rendering is shot twice, the home list with the section opened and the item, at 1280 and 390 px, light and dark. The person on one board (dee) is switched
        # between the two languages in this process (the server is in it) and put back; the shots are named home-agents-open-<lang>-<width>-<theme>.png and item-confirmed-<lang>-<width>-<theme>.png.
        from stackshot.web import uiprefs
        WORD = {"en": "Confirmed", "ko": HL.KOR["home.confirmed"].split(" ")[0]}
        OPEN_AGENTS = "() => { const d = document.querySelector('details[data-fold=\"agents-at-work\"]'); if (d) d.open = true; return !!d && d.open; }"
        try:
            for lang in ("en", "ko"):
                uiprefs.set_lang(HL.DEE, lang)
                for scheme in ("light", "dark"):
                    for width, phone in ((1280, False), (390, True)):
                        for what, path, row in (("home-agents-open", "/harbor/", "#agents-at-work #task-a-8 .ir-lconf"), ("item-confirmed", "/items/a8?board=harbor", ".istat .ir-lconf")):
                            tag = f"{what}, {lang}, {width} px, {scheme}"
                            ctx = br.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {}))
                            ctx.add_cookies([env.cookie(HL.DEE)])
                            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(env.base) else route.abort())
                            pg = ctx.new_page(); errs = []
                            pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                            resp = pg.goto(env.base + path, wait_until="load"); pg.wait_for_timeout(700)
                            check(f"{tag}: the address answers a page in {lang}", resp is not None and resp.status == 200 and f'<html lang="{lang}"' in pg.content(), resp.status if resp else None)
                            try: pg.wait_for_selector(row, state="attached", timeout=8000)      # the row is in the page already; the wait is a guard
                            except Exception: pass
                            if what == "home-agents-open": check(f"{tag}: the On agent section opens", pg.evaluate(OPEN_AGENTS))      # the item's own page has no section
                            pg.wait_for_timeout(200)
                            seen = pg.evaluate("(sel) => [...document.querySelectorAll(sel)].filter(e => e.checkVisibility()).map(e => e.innerText.trim())", row)
                            check(f"{tag}: the Last activity row says the confirm, shown ({WORD[lang]} <time>) after the row's own words", len(seen) >= 1 and all(s.startswith("· " + WORD[lang] + " ") for s in seen), seen)
                            check(f"{tag}: no script error", not errs, errs)
                            if SHOTS:
                                pg.evaluate("(sel) => { const e = [...document.querySelectorAll(sel)].find(e => e.checkVisibility()); if (e) e.scrollIntoView({block: 'center'}); }", row)
                                pg.screenshot(path=os.path.join(SHOTS, f"{what}-{lang}-{width}-{scheme}.png"), full_page=True)
                            ctx.close()
        finally:
            uiprefs.set_lang(HL.DEE, "ko")
        for a in api.values(): a.dispose()
        br.close()
finally:
    env.stop()
print(("ok" if not fails else "FAILED") + f": home look check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
