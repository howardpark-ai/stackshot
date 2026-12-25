"""The board's main user in a browser (run by .github/workflows/browser.yml, not in the suite loop): the owner is signed in on a seeded two-board Korean board (tests/_main_user.py: the real server of tests/_home_look.py
and five items of the owner's move, two decisions with Yes and No, a decision with three options, a step to finish and a step with a command in a Copy box) and presses every your-move action of the home, one by one, on a page reloaded
for each. A defect the owner would meet on the home fails here before it merges. Per rendering (1280 and 390 px, light and dark: four runs, each in a process and on a fresh board of its own, since Done and a pick use an item up):

  the home       answers a page, no script error, no error line (`.aerr`) shown, no closed section (no section or fold named closed, no heading of the Closed word)
  each action    of tests/_main_user.py ACTIONS (pick a card, type a note, Send, Done, Copy): the form's buttons can be pressed, the server answers the send with a 200 and `{sent}`, no error line shows, no script error, and the item's
                 record in the store is different afterwards (the result is read from the store, not only from the page)
  the row buttons the decision's Send button and the step's Done chip, at the left of the composer (above it in a form under 300 px): the same normal button height (32 px, 44 on a phone's coarse pointer, the copy button's), centred on the composer's row,
                 and the Send button sends a picked option with a typed note (the answer is read from the store)
                 the 44 px touch target is read from the stylesheet: the walk reads @media rules at the viewport's width (the pointer feature taken out) and @container rules at the width of the button's own container, and the page is
                 given the removed override and two like it as mutants, which the walk must report at 390 px (MUTANTS)
  an item link (`/<board>/items/<id>`) shows the item's full view and takes an answer there; the older `/?item=<board>/<id>` lands on it; neither sets a board chip, and the chip the person had stays marked
  an old canvas link (`/<board>/canvas/<n>`) lands on `/?board=..&canvas=..`: one frame, sandboxed with scripts only, at the raw address, the page's text shown inside it, no sideways scroll, no script error
  the Closed card  is a link, says the Closed word in Korean, opens the review page (a 200 with a main), with no script error

A failure prints `FAIL <rendering>: <what>`. The other board's rows (`sidekick`, a stand-in server's copy of the same rows) are drawn but not pressed: its forms post to an address the edge routes to another server. The page's network
is the loopback alone (fonts are stopped), as in tests/home_look_check.py.

    tests/run-suite main_user_check            -> the four runs, exit 0 / 1
    tests/run-suite main_user_check --width 390 --scheme dark       one run
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    MAIN_USER_SHOTS=<folder> saves a screenshot of each home and of each failing step there: main-<width>-<scheme>-<step>.png"""
import argparse, os, re, subprocess, sys, urllib.parse

SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
SHOTS = os.environ.get("MAIN_USER_SHOTS", "")
RENDERINGS = ((1280, "light"), (1280, "dark"), (390, "light"), (390, "dark"))

# The height rules that reach a button, in document order: [selector, condition text, min-height, height, max-height]. A rule counts when it applies at this viewport:
#  - an @media rule: its text with the pointer and hover features taken out (the headless browser's pointer may be fine where a phone's is coarse, so a coarse-pointer rule is taken to hold) must match now, so the 390 px width is read;
#  - an @container rule: the nearest ancestor of the button that is a size container (of the rule's name, when it has one) has a content width that meets the rule's width condition (min-width, max-width, width with < <= > >=);
#    a condition this walk cannot read (or, not, a height, a style query) is taken to hold, so the check fails loud rather than miss a rule;
#  - @supports, @layer and other grouping rules are walked into.
SIZING_JS = r"""(o) => {
  const own = (g) => document.querySelector(`[data-fold$=".${o.own}"] form[data-gid="${g}"]`);
  const mediaHolds = (text) => { const parts = text.split(/\s+and\s+/).filter(x => !/\(\s*(any-)?(pointer|hover)\s*:/.test(x)); return matchMedia(parts.length ? parts.join(' and ') : 'all').matches };
  const containerOf = (b, name) => { for (let e = b.parentElement; e; e = e.parentElement) { const cs = getComputedStyle(e);
    if (/inline-size|size/.test(cs.containerType) && (!name || cs.containerName.split(/\s+/).includes(name))) return {w: e.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)} } return null };
  const containerHolds = (b, r) => { const text = r.conditionText || '', c = containerOf(b, r.containerName || ''); if (!c || /\b(or|not)\b|style\(|height|block-size|inline-size\s*[<>:]/.test(text.replace(/container-type/g, ''))) return true;
    const w = c.w, cond = text.replace(/\s+/g, ' ');
    const feats = [...cond.matchAll(/\(\s*(min-|max-)?width\s*:\s*([\d.]+)px\s*\)/g)].map(m => m[1] === 'min-' ? w >= +m[2] : m[1] === 'max-' ? w <= +m[2] : w === +m[2])
      .concat([...cond.matchAll(/\(\s*width\s*(<=|>=|<|>)\s*([\d.]+)px\s*\)/g)].map(m => ({'<': w < +m[2], '<=': w <= +m[2], '>': w > +m[2], '>=': w >= +m[2]})[m[1]]))
      .concat([...cond.matchAll(/\(\s*([\d.]+)px\s*(<=|<)\s*width\s*(<=|<)\s*([\d.]+)px\s*\)/g)].map(m => (m[2] === '<' ? w > +m[1] : w >= +m[1]) && (m[3] === '<' ? w < +m[4] : w <= +m[4])));
    return feats.every(Boolean) };
  const sizing = (g, sel) => { const f = own(g), b = f && f.querySelector(sel), out = [];
    const walk = (rules, ctx) => { for (const r of rules) {
      if (r.cssRules && r.media) { if (mediaHolds(r.media.mediaText)) walk(r.cssRules, ctx + '@media ' + r.media.mediaText + ' ') }
      else if (typeof CSSContainerRule !== 'undefined' && r instanceof CSSContainerRule) { if (b && containerHolds(b, r)) walk(r.cssRules, ctx + '@container ' + r.conditionText + ' ') }
      else if (r.cssRules && !r.selectorText) walk(r.cssRules, ctx)
      else if (r.style && r.selectorText && b && b.matches(r.selectorText) && (r.style.minHeight || r.style.height || r.style.maxHeight)) out.push([r.selectorText, ctx, r.style.minHeight, r.style.height, r.style.maxHeight]) } };
    for (const sh of document.styleSheets) { try { walk(sh.cssRules, '') } catch (e) {} }
    return out };
  return {dec: sizing(o.dec, '.alead > .aside > button'), step: sizing(o.step, '.astepdone > button')} }"""
SIZ = {"own": "", "dec": "a3", "step": "a6"}      # "own" is filled from HL.OWN_NAME where it runs

# The old override PR 987 removed (a container rule that took the Done chip's 44 px minimum back to 0 in a narrow form), and two like it, added to the page's own styles: the walk must report the first two where the form is narrow
# (a phone) and leave them out where it is wide; it must leave out the third, a coarse-pointer rule under a 1000 px width, at 390 px.
MUTANTS = (
    ("the removed container override", "@container (max-width:559px){form[data-step]>.abox{grid-column:1/-1;grid-row:2}form[data-step]>.astepdone{min-height:0}form[data-step]>.astepdone>.b{min-height:0}}", "step", True, False),
    ("a container override on the Send button", "@container (max-width:559px){form.hanswer .alead>.aside>.b{height:20px}}", "dec", True, False),
    ("a coarse-pointer rule for a wide viewport only", "@media (pointer:coarse) and (min-width:1000px){.astepdone>.b,.alead>.aside>.b{min-height:0}}", "step", False, True),
)


def mutant_section(pg, check, own, width):
    """Each mutant of MUTANTS is added to the page as a style tag and the walk is run at 390 and at 1280 px: it must report the rule exactly where it applies (MUTANTS' two flags), and with the tag taken out the walk gives the result it gave before."""
    o = dict(SIZ, own=own); sizes = (390, 1280)

    def walk(w):
        pg.set_viewport_size({"width": w, "height": 800}); return pg.evaluate(SIZING_JS, o)
    try:
        before = {w: walk(w) for w in sizes}
        for what, css, who, on_phone, on_desktop in MUTANTS:
            pg.add_style_tag(content=css)
            try:
                for w, expect in zip(sizes, (on_phone, on_desktop)):
                    got = walk(w)[who]; reported = len(got) > len(before[w][who])
                    check(f"the walk {'reports' if expect else 'leaves out'} the mutant '{what}' at {w} px", reported == expect, got)
            finally:
                pg.evaluate("() => document.head.lastElementChild.remove()")
            for w in sizes:
                check(f"the page's rule list is back to the normal result after the mutant '{what}' at {w} px", walk(w) == before[w], None)
    finally:
        pg.set_viewport_size({"width": width, "height": 800})


def parent() -> int:
    bad = 0
    for width, scheme in RENDERINGS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--width", str(width), "--scheme", scheme])
        bad += r.returncode != 0
    print(("ok" if not bad else "FAILED") + f": main user check, {len(RENDERINGS)} renderings" + (f", {bad} failed" if bad else "")); sys.stdout.flush()
    return 1 if bad else 0


def one(width: int, scheme: str) -> int:
    import _main_user as MU
    import _home_look as HL
    tag = f"{width} px, {scheme}"; fails = []

    def check(name, cond, got=None):
        if not cond:
            fails.append(name); print(f"FAIL {tag}: {name}" + (f": {str(got)[:1200]}" if got is not None else ""), flush=True)

    def broke(name, e):
        """A step that raised: the FAIL line with the exception's first line, then the whole exception, which holds Playwright's call log (why a press could not be made)."""
        lines = str(e).splitlines() or [repr(e)]
        check(name, False, lines[0])
        print("\n".join(f"    {x}" for x in lines[1:]), flush=True)

    def english_left(keys, text):
        """The keys whose English text still shows in `text` (a page's visible text) while the Korean table has another word for them."""
        from stackshot.web import i18n
        lines = [w.strip() for w in text.splitlines() if w.strip()]
        return sorted(k for k in keys if i18n.EN[k] != HL.KOR.get(k) and any(w == i18n.EN[k] or w.startswith(i18n.EN[k] + ":") or f" · {i18n.EN[k]}:" in w for w in lines))

    env = MU.start()
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            try: br = p.chromium.launch()
            except Exception as e:
                print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); return 1
            phone = width < 600
            ctx = br.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {}))
            ctx.add_cookies([env.cookie(HL.ADA)])
            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(env.base) else route.abort())
            pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            if SHOTS: os.makedirs(SHOTS, exist_ok=True)

            def shot(step):
                if SHOTS:
                    try: pg.screenshot(path=os.path.join(SHOTS, f"main-{width}-{scheme}-{step}.png"), full_page=True)
                    except Exception: pass

            def errlines():
                return pg.evaluate("() => [...document.querySelectorAll('.aerr')].filter(e => !e.hidden && e.checkVisibility()).map(e => e.textContent.trim())")

            def home(*gids):
                resp = pg.goto(env.base + "/", wait_until="load")
                check("the home answers a page", resp is not None and resp.status == 200 and "<title>" in pg.content(), resp.status if resp else None)
                for gid in gids:
                    pg.wait_for_selector(f'[data-fold$=".{HL.OWN_NAME}"] form[data-gid="{gid}"]', state="attached", timeout=10000)
                pg.wait_for_timeout(700)      # the page's script has asked for the tokens and shown the forms

            def own(gid):
                """The row's form on the board's own sub-section (the other board's section holds a copy of the same rows)."""
                return pg.locator(f'[data-fold$=".{HL.OWN_NAME}"] form[data-gid="{gid}"]')

            home(*[a["gid"] for a in MU.ACTIONS]); shot("home")
            check("no script error on the home", not errs, errs); check("no error line on the home", not errlines(), errlines())
            # the side buttons of the composer row: the step's Done chip and the decision's Send button, at the left of the composer (stacked above it where the row is narrow, under 300 px): the same height, a normal
            # button's (32 px, the copy button's and the chips'; 44 px, a phone's touch target, on a coarse pointer), not the composer's (about 64 px); where they sit left of the composer they are centred on its row
            geo = pg.evaluate(r"""(o) => {
              const own = (g) => document.querySelector(`[data-fold$=".${o.own}"] form[data-gid="${g}"]`), rc = (e) => { const r = e.getBoundingClientRect(); return {t: r.top, b: r.bottom, l: r.left, r: r.right, h: r.height, w: r.width} };
              const one = (g, sel) => { const f = own(g), b = f && f.querySelector(sel), x = f && f.querySelector('.abox'); return b && x ? {btn: rc(b), box: rc(x), ta: rc(f.querySelector('textarea')), form: rc(f), cw: f.clientWidth - parseFloat(getComputedStyle(f).paddingLeft) - parseFloat(getComputedStyle(f).paddingRight), off: b.disabled, label: b.textContent.trim()} : null };
              const cp = document.querySelector(`[data-fold$=".${o.own}"] button.copy`);
              return {coarse: matchMedia('(pointer: coarse)').matches, dec: one(o.dec, '.alead > .aside > button'), step: one(o.step, '.astepdone > button'), copy: cp ? rc(cp).h : null} }""", {"own": HL.OWN_NAME, "dec": "a3", "step": "a6"})
            rules = pg.evaluate(SIZING_JS, dict(SIZ, own=HL.OWN_NAME)); geo["rules"] = rules
            mutant_section(pg, check, HL.OWN_NAME, width)
            check("the decision row has a Send button next to its composer, and the step row its Done chip", geo["dec"] is not None and geo["step"] is not None, geo)
            if geo["dec"] and geo["step"]:
                want = 44 if phone and geo["coarse"] else 32      # at 390 px the 44 px target is the stylesheet check above; the measured height is 44 only where the browser reports a coarse pointer, else the base 32 px
                # the 44 px target is proved through the stylesheet (headless Chromium reports a fine pointer at 390 px whatever the context asks for): the coarse-pointer rule gives every .b a min-height of 44 px and comes after the base rule (32 px),
                # and no other rule (the Done and Send selectors included) sets a height on the button; the measured height below is 44 too where the browser does report a coarse pointer
                if phone:
                    for who in ("dec", "step"):
                        rl = geo["rules"][who]; co = [i for i, r in enumerate(rl) if r[0] == ".b" and "coarse" in r[1] and r[2] == "44px"]; base = [i for i, r in enumerate(rl) if r[0] == ".b" and not r[1] and r[2] == "32px"]
                        check(f"{who}: the stylesheet gives the button a 44 px minimum on a coarse pointer, after the 32 px base rule", len(co) == 1 and len(base) == 1 and co[0] > base[0], rl)
                        check(f"{who}: no other rule sets the button's height (the Done and Send selectors leave the 44 px alone)", all(r[0] == ".b" for r in rl) and all(not r[3] and not r[4] for r in rl), rl)
                else:
                    check("the browser's pointer is fine on the desktop", not geo["coarse"], geo["coarse"])
                for who in ("dec", "step"):
                    g = geo[who]
                    check(f"{who}: the button is a normal button's height ({want} px), not the composer's ({g['box']['h']:.0f} px tall)", abs(g["btn"]["h"] - want) <= 1.5 and g["btn"]["h"] < g["box"]["h"], g)
                    stacked = g["btn"]["b"] <= g["box"]["t"] + 1      # the row is narrow (a form under 300 px wide): the button sits above the composer
                    check(f"{who}: the button sits at the composer's left, or above it where the form is under 300 px wide ({g['cw']:.0f} px)", stacked == (g["cw"] < 300) and (stacked or g["btn"]["r"] <= g["box"]["l"] + 1), g)
                    share = g["ta"]["w"] / g["cw"]
                    check(f"{who}: at {width} px the button stays left of the composer on its row, with no phone exception; the input is {g['ta']['w']:.0f} px of the {g['cw']:.0f} px form ({share:.0%})", not stacked and share >= 0.35, g)
                    if not stacked: check(f"{who}: the button is centred on the composer's row", abs((g["btn"]["t"] + g["btn"]["b"]) / 2 - (g["box"]["t"] + g["box"]["b"]) / 2) <= 1.5, g)
                check("the two buttons are the same height", abs(geo["dec"]["btn"]["h"] - geo["step"]["btn"]["h"]) <= 0.5, geo)
                if geo["copy"] is not None: check("the buttons are the copy button's height", abs(geo["dec"]["btn"]["h"] - geo["copy"]) <= 1.5, geo)
                check("the decision's Send button reads Send and is off until a card is picked or a note is typed", geo["dec"]["label"] and geo["dec"]["off"], geo["dec"])
            closed = pg.evaluate(r"""(w) => ({
              sections: [...document.querySelectorAll('main section, main details')].filter(e => /closed/i.test(e.id || '') || /closed/i.test(e.getAttribute('data-fold') || '')).map(e => e.id || e.getAttribute('data-fold')),
              headings: [...document.querySelectorAll('main h2, main h3')].filter(e => e.textContent.trim().startsWith(w)).map(e => e.textContent.trim())})""", MU.CLOSED_KO)
            check("the home draws no closed section", not closed["sections"] and not closed["headings"], closed)

            # A browser may refuse the clipboard write only after the person has gone on to the note. The older copy way (a hidden textarea it selects) runs then, and it gives the focus back: the typing stays in the note.
            try:
                home("a9"); f = own("a9"); ta = f.locator("textarea")
                pg.evaluate("() => { navigator.clipboard.writeText = () => new Promise((_, no) => { window.__refuse = () => no(new Error('refused')) }) }")
                f.locator("xpath=ancestor::li[1]").locator("button.copy").first.click()
                ta.focus(); pg.keyboard.type("A note ")
                pg.evaluate("() => window.__refuse()")
                pg.keyboard.type("for the step.")
                check("a9: a copy refused while the note is being typed leaves the typing in the note", ta.input_value() == "A note for the step." and ta.evaluate("t => t === document.activeElement"), (ta.input_value(), pg.evaluate("() => document.activeElement.tagName")))
                ta.fill("")
            except Exception as e:
                broke("a9: a copy refused while the note is being typed", e); shot("late-copy")

            for a in MU.ACTIONS:
                gid = a["gid"]; step = f"{gid}"
                try:
                    act = ("open",); home(gid); f = own(gid)
                    check(f"{gid}: the row's form is shown", f.is_visible(), None)
                    before = MU.stored(gid); sent = None; picked = None
                    for act in a["press"]:
                        if act[0] == "pick":
                            picked = f.locator("label.acard").nth(act[1]).locator("input").get_attribute("value")      # the option the card stands for (the cards list the recommended one first), read from the page
                            f.locator("label.acard").nth(act[1]).click()
                        elif act[0] == "type": f.locator("textarea").fill(act[1])
                        elif act[0] == "copy": f.locator("xpath=ancestor::li[1]").locator("button.copy").first.click()
                        elif act[0] in ("send", "lead"):
                            if act[0] == "lead":      # the decision's Send button at the left of the composer: off until a card is picked or a note is typed, on after, and it posts the answer
                                btn = f.locator(".alead > .aside > button")
                                check(f"{gid}: the Send button left of the composer is on once a card is picked and a note is typed", btn.count() == 1 and btn.is_enabled(), btn.count())
                            else: btn = f.locator(f'button.sendbtn[value="{act[1]}"]') if act[1] in ("answer", "note") else f.locator(f'button[name="act"][value="{act[1]}"]')      # the arrow, or the step's Done chip
                            with pg.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/answer"), timeout=10000) as ri:
                                btn.click()
                            sent = ri.value
                            if act[0] == "lead":
                                body = urllib.parse.parse_qs(sent.request.post_data or "")
                                check(f"{gid}: the answer sent by the left button holds the picked option, the note and act=answer", bool(picked) and body.get("choice") == [picked] and body.get("text") == ["A note with the pick."] and body.get("act") == ["answer"], (sent.request.post_data or "")[:300])
                                pg.wait_for_timeout(300); rec = (MU.answers(gid) or [{}])[-1]
                                check(f"{gid}: the item's record holds the picked option and the note (the answer landed)", bool(picked) and rec.get("choice") == picked and rec.get("text") == "A note with the pick.", rec)
                    if sent is not None:
                        check(f"{gid}: the server takes the send", sent.status == 200, sent.status)
                        pg.wait_for_timeout(700)      # the page then opens where the server said
                        check(f"{gid}: no error line after the send", not errlines(), errlines())
                    check(f"{gid}: the item's record is different after the press", MU.stored(gid) != before)
                    check(f"{gid}: no script error", not errs, errs)
                except Exception as e:
                    broke(f"{gid}: the action could be pressed (at {act[0]})", e); shot(step)
                errs.clear()

            # an item link (`/<board>/items/<id>`, as a Slack message, a brain page or a bookmark holds it) is the item's one address: the full view, and an answer from that page is taken
            old = f"/{MU.OLD_LINK['board']}/items/{MU.OLD_LINK['gid']}"
            probe = ("() => ({path: location.pathname, title: (document.querySelector('#brief-page h1') || {}).textContent || '', body: (document.getElementById('brief-page') || {}).innerText || '', "
                     "full: !!document.querySelector('main.briefpage article.bitem'), marked: [...document.querySelectorAll('nav.bchips a.bchip[aria-current]')].map(e => e.getAttribute('href'))})")
            pg.goto(env.base + "/", wait_until="load"); pg.wait_for_timeout(600); plain_marks = pg.evaluate(probe)["marked"]      # the chip row of `/` with nothing asked for: what "no chip set" marks
            try:
                resp = pg.goto(env.base + old, wait_until="load"); pg.wait_for_timeout(600)
                at = pg.evaluate(probe)
                check(f"{old} shows the item's full view at that address and sets no board chip", resp is not None and resp.status == 200 and at["path"] == old and at["full"] and at["marked"] == plain_marks, (resp.status if resp else None, at, plain_marks))
                check(f"{old}: the view holds the item (its title, not an error)", "old link" in at["title"] and len(at["body"]) > 40, at)
                check(f"{old}: no script error on the landing", not errs, errs); shot("old-link")
                sheet_keys = ("brief.box.decide", "item.ask.recommend", "item.ask.stakes", "item.ask.by")
                check(f"{old}: the view's box title and ask labels are Korean (no English)", not english_left(sheet_keys, at["body"]), (english_left(sheet_keys, at["body"]), at["body"][:300]))
                korean = [HL.KOR["brief.box.decide"], HL.KOR["item.ask.recommend"], HL.KOR["item.ask.stakes"] + ": ", " \u00b7 " + HL.KOR["item.ask.by"] + ": "]
                check(f"{old}: the view shows its Korean box title and ask labels", all(w in at["body"] for w in korean), ([w for w in korean if w not in at["body"]], at["body"][:300]))
                form = pg.locator("#brief-page form:has(label.acard)").first
                before = MU.stored(MU.OLD_LINK["gid"])
                form.locator("label.acard").nth(0).click()
                with pg.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/answer"), timeout=10000) as ri:
                    form.locator('button.sendbtn[value="answer"]').click()
                check(f"{old}: the answer from the full view is taken (a 200 with `sent`)", ri.value.status == 200, ri.value.status)
                pg.wait_for_timeout(900)
                after = pg.evaluate(probe)
                check(f"{old}: after the answer the page is still the item's full view (never an error page)", after["path"] == old and after["full"] and "not found" not in after["body"].lower() and not errlines(), (after, errlines()))
                check(f"{old}: the item's record is different after the answer", MU.stored(MU.OLD_LINK["gid"]) != before)
                check(f"{old}: no script error after the answer", not errs, errs)
            except Exception as e:
                broke(f"{old}: the item link opened and was answered", e); shot("old-link")
            errs.clear()

            # the older address `/?item=<board>/<id>`: one hop to the same full view, which marks the chip the person had (the home they came from) and sets none of its own
            canon = f"/?item={MU.OLD_LINK['board']}/{MU.OLD_LINK['gid']}"
            for label, had in ((f"{canon} from `/`", "/"), (f"{canon} from a board chip", f"/?board={MU.OLD_LINK['board']}")):
                try:
                    pg.goto(env.base + had, wait_until="load"); pg.wait_for_timeout(600); had_marks = pg.evaluate(probe)["marked"]
                    resp = pg.goto(env.base + canon, wait_until="load"); pg.wait_for_timeout(600)
                    at = pg.evaluate(probe)
                    check(f"{label}: lands on the item's full view", resp is not None and resp.status == 200 and at["path"] == old and at["full"] and "old link" in at["title"], (resp.status if resp else None, at))
                    check(f"{label}: the chip row marks the chip of {had}", at["marked"] == had_marks and (had == "/") == (had_marks == plain_marks), (at, had_marks, plain_marks))
                    check(f"{label}: no script error", not errs, errs)
                except Exception as e:
                    broke(f"{label}: the older item address opened", e); shot("canonical-link")
                errs.clear()

            # an old canvas link (`/<board>/canvas/<n>`, as an item's text or a bookmark holds it) opens the canvas in the `/` shell: the bar and one sandboxed frame that shows the page
            cv = MU.CANVAS; old = f"/{cv['board']}/canvas/{cv['number']}"
            try:
                resp = pg.goto(env.base + old, wait_until="load")      # the one 302 is followed by the browser
                at = pg.evaluate("() => ({path: location.pathname, board: new URLSearchParams(location.search).get('board'), canvas: new URLSearchParams(location.search).get('canvas'), "
                                 "frames: [...document.querySelectorAll('iframe')].map(f => ({sandbox: f.getAttribute('sandbox'), src: f.getAttribute('src'), h: f.getBoundingClientRect().height, w: f.getBoundingClientRect().width})), "
                                 "wide: document.documentElement.scrollWidth > window.innerWidth + 1, bar: (document.querySelector('header') || {}).innerText || ''})")
                check(f"{old} lands on the shell: / with the board and the canvas in the address", resp is not None and resp.status == 200 and at["path"] == "/" and at["board"] == cv["board"] and at["canvas"] == str(cv["number"]), (resp.status if resp else None, at))
                check(f"{old}: one frame, sandboxed with scripts only, at the raw address", len(at["frames"]) == 1 and at["frames"][0]["sandbox"] == "allow-scripts" and at["frames"][0]["src"] == f"/{cv['board']}/canvas/{cv['number']}/raw", at["frames"])
                check(f"{old}: the bar names the canvas", cv["title"] in at["bar"], at["bar"])
                inside = pg.frame_locator("iframe").locator("body")
                inside.wait_for(timeout=10000)
                check(f"{old}: the canvas's page is shown inside the frame", cv["word"] in inside.inner_text(), inside.inner_text()[:200])
                check(f"{old}: the frame has room and the page does not scroll sideways", at["frames"][0]["h"] > 100 and at["frames"][0]["w"] > 200 and not at["wide"], at)
                check(f"{old}: no script error on the canvas", not errs, errs); shot("old-canvas")
                still = pg.evaluate("() => location.pathname + location.search")
                check(f"{old}: the shell's address does not move again", still.startswith("/?board=") and "canvas=" in still, still)
            except Exception as e:
                broke(f"{old}: the old canvas link opened in the shell", e); shot("old-canvas")
            errs.clear()

            home()
            tile =pg.locator('nav#counts a.hcard[href*="/closed"]')
            check("the Closed card is one link to the review page", tile.count() == 1, tile.count())
            if tile.count() == 1:
                check("the Closed card says the Closed word in Korean", MU.CLOSED_KO in tile.inner_text(), tile.inner_text())
                try:
                    with pg.expect_navigation(timeout=10000) as nav: tile.click()
                    pg.wait_for_timeout(700)
                    check("the Closed card opens the review page", nav.value.status == 200 and "/closed" in pg.url and pg.locator("main").count() > 0, (nav.value.status, pg.url))
                    check("no script error on the review page", not errs, errs); shot("closed")
                    closed_keys = ("closed.new", "closed.new_none", "closed.last14", "closed.last14_note", "state.done")
                    closed_text = pg.inner_text("main")
                    check("the review page shows the closed.* words and the sidekick's Done in Korean (no English)", not english_left(closed_keys, closed_text), (english_left(closed_keys, closed_text), closed_text[:400]))
                except Exception as e:
                    broke("the Closed card opens the review page", e); shot("closed")
            ctx.close(); br.close()
    finally:
        env.stop()
    print(("ok" if not fails else "FAILED") + f": main user check, {tag}" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
    return 1 if fails else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--width", type=int); ap.add_argument("--scheme", choices=("light", "dark"))
    a = ap.parse_args()
    code = one(a.width, a.scheme) if a.width and a.scheme else parent()
    sys.stdout.flush(); os._exit(code)
