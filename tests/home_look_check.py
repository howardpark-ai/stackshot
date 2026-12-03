"""Board-home look check (a browser; run by .github/workflows/home-look.yml, not in the suite loop). tests/all_boards_check.py draws the page from a stub (rows put in by hand, a text-replaced board) and asserts geometry;
this one starts the REAL server (tests/_home_look.py: the real app, a members file with two named boards, a person on both and one on a single board, several items on each, Korean on from a small locale folder of its
own) and holds what a browser really draws to a fixed list of rules (tests/_home_look_rules.py, proved on known-bad pages by tests/home_look_rules_scenario.py):

  empty-region     no empty visible block (an element with no text, no media and nothing painted that takes room, as an empty `div.bnote` did), and no block with children and words that renders with no size
  repeated-text    no two adjacent blocks with the same words (a stats line twice under `all`), no `harbor#harbor#231`
  setting-agrees   the title names what the chips mark, a tag does not repeat the title, nothing else in the header marks a board (a menu check)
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
OPEN_MENU = "() => document.querySelectorAll('details.bsw').forEach(d => d.open = true)"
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
                    pg.evaluate(OPEN_MENU)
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
                        pg.evaluate("() => { document.querySelectorAll('details.bsw').forEach(d => d.open = false); window.scrollTo(0, 0); }")
                        pg.screenshot(path=os.path.join(SHOTS, f"home-{scope}-{width}-{scheme}.png"), full_page=True)
                    ctx.close()
        for a in api.values(): a.dispose()
        br.close()
finally:
    env.stop()
print(("ok" if not fails else "FAILED") + f": home look check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
