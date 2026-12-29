"""Browser check (run by .github/workflows/browser.yml, not in the suite loop): the pages of a member who is not on the board the server at `/` serves, as a person sees them. The servers are
tests/_member_boards.py; the browser's requests are handed to them with that member's session, as the proxy in front would hand them on. At 390 px (touch) and 1280 px it checks that:

  - home, then a tap on the Closed count card, opens the Closed page;
  - home, the Closed page and a refused page have the header, nothing on them sits against the top edge of the window, and none scrolls sideways;
  - a refused page has a link back to `/`;
  - there is no script error.

Then the left menu of that member, who has no sala account, at both widths, light and dark: at 390 px a button opens it and a tap outside closes it, at 1280 px it stands at the left, clear of the page;
the frame is the owner's (a fold button, the icon and the account name at the menu's head, no `stackshot: <name>` title on the page, the account row at the foot with the address, theme, language and sign out; folded, the docked menu is icons alone and its popup keeps its words), every row is there, a tap on each opens its page (a sala screen's row, the not-set-up page), and the button lies over no control and no words. Screenshots: the menu, the Chat page, the Shell page.

A member sees no side panel and no button for it, the admin sees both, and neither a title at the top of `/`. At 1100 px, the narrowest width with the member menu docked, an item page shows every count card's label whole, also with the longest Korean one, for the admin with the panel pinned and for a member. Last, a member on two boards, one of them their own: from `/` a tap on Search, Open items or Projects opens that board's page.

    tests/run-suite member_pages_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    MEMBER_PAGES_SHOTS=<folder> also saves a screenshot of each page there."""
import json, os, pathlib, re, sys
from urllib.parse import urljoin, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _member_boards
from _member_boards import BOARD

SHOTS = os.environ.get("MEMBER_PAGES_SHOTS", "")
GAP = 6      # px: the least a page's first line stands below the top edge
fails = []


def check(name, cond, got=None):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond or got is None else f"  :: {str(got)[:900]}"), flush=True)
    if not cond:
        fails.append(name)


# the page's status, the top of its highest visible thing (a line of text, a field or a box drawn with a top edge, as a count card is), what scrolls sideways, and whether the header and a way home are there
LOOK = r"""() => {
  const tops = [];
  const floats = e => { for (let a = e; a && a !== document.body; a = a.parentElement) if (getComputedStyle(a).position === 'fixed') return true; return false; };
  for (const e of document.body.querySelectorAll('*')) {
    if (['SCRIPT', 'STYLE', 'TEMPLATE'].includes(e.tagName)) continue;
    const own = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) || e.tagName === 'INPUT';
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    const boxed = parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== 'none' && s.borderTopColor !== 'rgba(0, 0, 0, 0)';
    if ((own || boxed) && r.width > 1 && r.height > 1 && r.bottom + window.scrollY > 0 && s.visibility !== 'hidden' && !floats(e)) tops.push([Math.round(r.top + window.scrollY), e.tagName + '.' + e.className]);
  }
  tops.sort((a, b) => a[0] - b[0]);
  const note = document.getElementById('conn');
  return {first: tops[0] || null, notice: !!note && note.getClientRects().length > 0, sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          header: !!document.querySelector('header.top'), home: !!document.querySelector('a[href="/"]'), text: document.body.innerText.slice(0, 200)};
}"""


# the left menu's rows as that member sees them: (the row, its name, what a tap opens: the end of the page's path, "" for a greyed row)
MENU = (("search", "Search", "/search"), ("chat", "Chat", "/chat"), ("open", "Open items", "/open"), ("done", "Closed", "/closed"), ("projects", "Projects", "/projects"),
        ("canvas", "Canvas", "/canvas"), ("overview", "Overview", "/not-set-up/overview"), ("jobs", "Scheduled jobs", "/not-set-up/jobs"), ("shell", "Shell", "/not-set-up/shell"))
# the menu's rows and colors (lightness 0 to 1), whether it and its button are drawn, how far it reaches and where the page starts, what the button lies over, the current row
MENU_LOOK = r"""() => {
  const nav = document.getElementById('mm'), button = document.getElementById('mm-show'), main = document.querySelector('#layout > main');
  const shown = e => !!e && e.getClientRects().length > 0;
  const light = c => { const v = (c.match(/[\d.]+/g) || []).map(Number); return (0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]) / 255; };
  const under = [];
  if (shown(button)) {
    const b = button.getBoundingClientRect();
    const met = r => r.width > 1 && r.height > 1 && r.left < b.right - 1 && r.right > b.left + 1 && r.top < b.bottom - 1 && r.bottom > b.top + 1;
    const seen = e => e !== button && !button.contains(e) && !nav.contains(e) && shown(e) && getComputedStyle(e).visibility !== 'hidden';
    for (const e of document.body.querySelectorAll('a[href], button, input, select, textarea'))
      if (seen(e) && met(e.getBoundingClientRect())) under.push(e.tagName + '#' + e.id + '.' + e.className);
    const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = texts.nextNode(); n; n = texts.nextNode()) {
      if (!n.textContent.trim() || ['SCRIPT', 'STYLE', 'TEMPLATE'].includes(n.parentElement.tagName) || !seen(n.parentElement)) continue;
      const range = document.createRange(); range.selectNodeContents(n);
      if ([...range.getClientRects()].some(met)) under.push(n.textContent.trim().slice(0, 40));
    }
    const at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    if (at && !button.contains(at)) under.push('itself under ' + at.tagName + '#' + at.id + '.' + at.className);
  }
  return {brands: [...document.querySelectorAll('header.top .site')].filter(shown).map(e => e.innerText.trim()),      // a title in the header stands beside the menu's own head
          bare: [...document.querySelectorAll('header.top')].some(h => shown(h) && parseFloat(getComputedStyle(h).borderBottomWidth) > 0 && !h.innerText.trim() && ![...h.querySelectorAll('button')].some(shown)),      // a ruled header with nothing in it is a stray line
          rows: nav ? [...nav.querySelectorAll('.mm-r')].map(e => [e.id.slice(3), e.innerText.trim()]) : [], menu: shown(nav), button: shown(button), under,
          reach: shown(nav) ? nav.getBoundingClientRect().right : 0, start: main ? main.getBoundingClientRect().left : 0,
          paper: nav ? light(getComputedStyle(nav).backgroundColor) : -1, ink: nav ? light(getComputedStyle(nav).color) : -1,
          current: nav ? [...nav.querySelectorAll('[aria-current]')].map(e => e.id.slice(3)).join() : ''};
}"""


# the count cards: each label, how far it is cut sideways, how far it ends below its card, and the card's height
CARDS_LOOK = r"""label => {
  const spans = [...document.querySelectorAll('#counts a.hcard span')];
  const agents = document.querySelector('#counts a[href$="#agents-at-work"] span');
  if (label && agents) agents.textContent = label;
  return {pinned: document.body.classList.contains('panel-pin'), menu: !!document.getElementById('mm')?.getClientRects().length,
          cards: spans.map(s => { const c = s.parentElement.getBoundingClientRect(), r = s.getBoundingClientRect();
            return {label: s.innerText, cut: s.scrollWidth - s.clientWidth, below: Math.round(r.bottom - c.bottom), height: Math.round(c.height)}; })};
}"""
LONG_KOREAN = "\uc5d0\uc774\uc804\ud2b8 \uc791\uc5c5 \uc911"      # "Agents at work" in the Korean catalog


def narrow_cards(boards, browser):
    """The narrowest page with the menu docked: a count card's label wraps, and is never cut, for the admin with the side panel pinned and for a member, who has none."""
    for who in ("ada", "zed"):
        context = browser.new_context(viewport={"width": 1100, "height": 800})
        page = context.new_page()
        page.route("**/*", handler(boards, who))
        page.goto(BOARD + "/shop/items/a2")
        for name, label in (("as drawn", ""), ("in Korean", LONG_KOREAN)):
            got = page.evaluate(CARDS_LOOK, label)
            if SHOTS:
                page.screenshot(path=f"{SHOTS}/cards-1100-{who}-{name.split()[-1].lower()}.png")
            here = f"1100 px, {who}, labels {name}"
            check(f"{here}: " + ("no member menu, the panel pinned" if who == "ada" else "the menu is docked, the panel not there"), got["menu"] == (who != "ada") and got["pinned"] == (who == "ada"), got)
            check(f"{here}: every count card shows its label whole", len(got["cards"]) == 5 and all(c["cut"] <= 0 and c["below"] <= 0 for c in got["cards"]), got["cards"])
            check(f"{here}: the five cards are one height", len({c["height"] for c in got["cards"]}) == 1, got["cards"])
        context.close()


def side_panel(boards, browser):
    """What a member and the admin see of the side panel: the member no panel and no button for it, at both widths; the admin both. Neither sees a title at the top of `/`."""
    for width, height, touch in ((390, 844, True), (1280, 900, False)):
        for who in ("zed", "pia", "ada"):
            context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=touch, has_touch=touch)
            page = context.new_page()
            page.route("**/*", handler(boards, who))
            page.goto(BOARD + "/")
            got = page.evaluate("""() => ({panel: !!document.getElementById('panel'), button: !!document.getElementById('panel-open'), pinned: document.body.classList.contains('panel-pin'),
                                        title: !!document.querySelector('header.top .site')})""")
            if who == "ada":
                check(f"{width} px, admin: the side panel and its button", got["panel"] and got["button"], got)
            else:
                check(f"{width} px, {who}: no side panel, no button for it", not (got["panel"] or got["button"] or got["pinned"]), got)
            check(f"{width} px, {who}: no title at the top", not got["title"], got)
            context.close()


def own_board_rows(boards, browser):
    """pia is on shop and barn, and barn is made their own personal board: from `/`, which names no board, a tap on Search, Open items or Projects opens barn's page, not home again. It changes the fixture's files, so it runs last."""
    from stackshot.core import config as _cfg
    _cfg.CFG["board_create"] = {"boards_dir": str(boards.root)}
    toml = boards.root / "barn" / "stackshot.toml"
    text, hits = re.subn(r'(?m)^kind = "shared"', 'kind = "personal"', toml.read_text(encoding="utf-8"))
    assert hits == 1, hits
    toml.write_text(text, encoding="utf-8")
    listed = json.loads(boards.members.read_text(encoding="utf-8"))
    for key, record in listed.items():
        if key != "pia":
            record["boards"] = [b for b in record["boards"] if b != "barn"]
    boards.members.write_text(json.dumps(listed), encoding="utf-8")
    for width, height, touch in ((390, 844, True), (1280, 900, False)):
        context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=touch, has_touch=touch)
        page = context.new_page()
        page.route("**/*", handler(boards, "pia"))
        press = (lambda target: target.tap()) if touch else (lambda target: target.click())
        for rid in ("search", "open", "projects"):
            page.goto(BOARD + "/")
            if touch:
                press(page.locator("#mm-show"))
            row = page.locator(f"#mm-{rid}")
            href = row.get_attribute("href")
            check(f"{width} px, own board, {rid}: the row at `/` names that board", href == f"/{rid}?board=barn", href)
            with page.expect_navigation() as moved:
                press(row)
            got = page.evaluate(MENU_LOOK)
            check(f"{width} px, own board, {rid}: a tap opens its page", moved.value.status == 200 and urlsplit(page.url).path.endswith("/" + rid) and got["current"] == rid, (moved.value.status, page.url, got["current"]))
        context.close()


def handler(boards, who):
    def handle(route):
        req = route.request
        u = urlsplit(req.url)
        if f"{u.scheme}://{u.netloc}" != BOARD:
            return route.abort()
        if "live=1" in u.query.split("&"):      # the live stream never ends, and requests are answered here, on the browser's own thread: left open, never refused (a refusal puts up the connection notice, which pushes the page down)
            return None
        headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "cookie", "content-length", "accept-encoding")}
        address = u.path + ("?" + u.query if u.query else "")
        r = boards.send(req.method, address, who, headers, content=req.post_data_buffer)
        for _ in range(5):      # followed here: a redirect handed to the browser goes to the network, which has no such host
            to = urlsplit(urljoin(BOARD + address, r.headers.get("location", "")))
            if r.status_code not in (301, 302, 303, 307, 308) or f"{to.scheme}://{to.netloc}" != BOARD:
                break
            address = to.path + ("?" + to.query if to.query else "")
            r = boards.send("GET", address, who, headers)
        route.fulfill(status=r.status_code, headers={k: v for k, v in r.headers.items() if k.lower() not in ("content-length", "content-encoding", "transfer-encoding", "connection")}, body=r.content)
    return handle


def walk_frame(page, here, touch, press, opened, shot):
    """The owner's frame around a member's menu: its head, its account row and popup, and on a wide screen the fold."""
    check(f"{here}: no `stackshot: <name>` title on the page", page.locator(".acct-n").count() == 0, page.locator(".acct-n").all_inner_texts())
    opened()
    head = [page.locator(s).is_visible() for s in ("#mm-fold", "#mm .mm-mark img", "#mm .mm-mark .mm-l", "#mm-acc")]
    check(f"{here}: the fold button, the icon, the account name and the account row are in the menu", all(head) and page.locator("#mm .mm-mark .mm-l").inner_text() == "zed", head)
    if not all(head):      # no frame to walk: the rows below are still tapped
        return
    press(page.locator("#mm-acc"))
    words = page.locator("#mm-pop").inner_text() if page.locator("#mm-pop").is_visible() else ""
    check(f"{here}: the account row opens the address, theme, language and sign out", all(w in words for w in ("zed@example.invalid", "Theme", "Language", "Sign out")), words)
    box = page.locator("#mm-pop").bounding_box()
    size = page.viewport_size
    check(f"{here}: the popup is whole on the screen", bool(box) and box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= size["width"] and box["y"] + box["height"] <= size["height"], (box, size))
    shot("account")
    page.keyboard.press("Escape")
    if touch:
        return
    wide = page.locator("#mm").bounding_box()["width"]
    press(page.locator("#mm-fold"))
    narrow = page.locator("#mm").bounding_box()["width"]
    check(f"{here}: the fold button leaves a strip of icons", narrow < 80 < wide and page.locator("#mm-fold").get_attribute("aria-expanded") == "false", (wide, narrow))
    shot("folded")
    press(page.locator("#mm-acc"))
    label = page.locator("#mm-signOut .mm-l").bounding_box()
    check(f"{here}: folded, the popup keeps its words", bool(label) and label["width"] > 20, label)
    page.keyboard.press("Escape")
    press(page.locator("#mm-fold"))
    check(f"{here}: the fold button brings the words back", page.locator("#mm").bounding_box()["width"] == wide)


def walk_menu(boards, browser):
    """The left menu of zed, who has no sala account: opened, every row tapped and followed, at both widths, light and dark."""
    for width, height, touch in ((390, 844, True), (1280, 900, False)):
        for scheme in ("light", "dark"):
            context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=touch, has_touch=touch, color_scheme=scheme)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", handler(boards, "zed"))
            here = f"{width} px {scheme}"
            press = (lambda target: target.tap()) if touch else (lambda target: target.click())

            def shot(name):
                if SHOTS:
                    page.screenshot(path=f"{SHOTS}/{name}-{width}-{scheme}.png")

            def opened():
                """The menu in view: at phone width through its button, at desktop width as it stands."""
                got = page.evaluate(MENU_LOOK)
                if touch and got["button"] and not got["menu"]:
                    press(page.locator("#mm-show"))
                    got = page.evaluate(MENU_LOOK)
                return got

            page.goto(BOARD + "/")
            first = page.evaluate(MENU_LOOK)
            check(f"{here}: the menu " + ("waits behind its button" if touch else "stands at the left with no button"), (first["button"], first["menu"]) == (touch, not touch), first)
            got = opened()
            shot("menu")
            check(f"{here}: every row is in the menu, under its name", got["menu"] and got["rows"] == [[rid, name] for rid, name, _to in MENU], got["rows"])
            check(f"{here}: the menu takes the {scheme} colors", got["rows"] and (got["paper"] > got["ink"] if scheme == "light" else got["paper"] < got["ink"]), (got["paper"], got["ink"]))
            if not got["menu"]:      # no menu to walk
                context.close()
                continue
            if touch:
                page.touchscreen.tap(width - 10, height // 2)
                check(f"{here}: a tap outside closes the menu", not page.evaluate(MENU_LOOK)["menu"])
            else:
                check(f"{here}: the page starts clear of the menu", got["start"] >= got["reach"], (got["reach"], got["start"]))
            page.goto(BOARD + "/")
            walk_frame(page, here, touch, press, opened, shot)

            for rid, name, to in MENU:
                page.goto(BOARD + "/")
                opened()
                row = page.locator(f"#mm-{rid}")
                if row.count() != 1:
                    check(f"{here}, {rid}: the row is there", False, row.count())
                    continue
                if not to:
                    check(f"{here}, {rid}: greyed, no link", row.get_attribute("aria-disabled") == "true" and row.get_attribute("href") is None)
                    continue
                row.scroll_into_view_if_needed()
                box = row.bounding_box()
                check(f"{here}, {rid}: a row a finger can hit", bool(box) and box["height"] >= 44, box)
                with page.expect_navigation() as moved:
                    press(row)
                status, path = moved.value.status, urlsplit(page.url).path
                check(f"{here}, {rid}: a tap opens its page", status == 200 and (path == to if rid == "chat" else path.endswith(to)), (status, page.url))      # Chat stays at /chat itself
                got = page.evaluate(MENU_LOOK)
                check(f"{here}, {rid}: the page has the menu, that row marked", len(got["rows"]) == len(MENU) and got["current"] == rid, (got["current"], len(got["rows"])))
                check(f"{here}, {rid}: the menu's button lies over nothing", not got["under"], got["under"])
                check(f"{here}, {rid}: the menu's head is the only brand, the header has none", not got["brands"], got["brands"])
                check(f"{here}, {rid}: no empty header bar", not got["bare"])
                if "/not-set-up/" in to or rid == "chat":
                    top = page.locator("#layout > main h1").bounding_box()["y"]
                    check(f"{here}, {rid}: the heading stands clear of the top of the window", top >= GAP, top)
                wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                check(f"{here}, {rid}: no sideways scroll", wide <= 0, wide)
                if rid == "canvas":      # the whole card is the link: pressed at its far corner, away from the title
                    card = page.locator("li.cvrow")
                    box = card.bounding_box() if card.count() == 1 else None
                    check(f"{here}, {rid}: the list has the board's one canvas, a row a finger can hit", bool(box) and box["height"] >= 44, box)
                    if box:
                        spot = (box["x"] + box["width"] - 8, box["y"] + box["height"] - 6)
                        with page.expect_navigation() as opened_one:
                            page.touchscreen.tap(*spot) if touch else page.mouse.click(*spot)
                        frame = page.frame_locator("iframe").locator("body").inner_text()
                        check(f"{here}, {rid}: a tap on the row opens that canvas", opened_one.value.status == 200 and urlsplit(page.url).path.endswith("/canvas/1") and "shop canvas page" in frame, (page.url, frame[:200]))
                if "/not-set-up/" in to or rid == "chat":
                    said = page.locator("#layout > main").inner_text()
                    check(f"{here}, {rid}: the page says it is not set up yet", f"{name} is not set up yet. It comes with your own machine." in said, said[:300])
                    if rid in ("chat", "shell"):
                        shot(rid)

            page.goto(BOARD + "/shop/items/a2")      # an item, with its answer box
            got = page.evaluate(MENU_LOOK)
            shot("item")
            check(f"{here}, an item: the header has no brand", not got["brands"], got["brands"])
            check(f"{here}, an item: the menu or its button is there and the button lies over nothing", (got["button"] or got["menu"]) and not got["under"], got)
            check(f"{here}: no script error", not errors, errors[:3])
            context.close()


def main():
    from playwright.sync_api import sync_playwright
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True)
    with _member_boards.Boards("member-pages-", instance=True) as boards, sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); return 1
        for width, height, touch in ((390, 844, True), (1280, 900, False)):
            context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=touch, has_touch=touch)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", handler(boards, "zed"))

            def look(name, status, want):
                got = page.evaluate(LOOK)
                if SHOTS:
                    page.screenshot(path=f"{SHOTS}/{name}-{width}.png", full_page=True)
                check(f"{width} px, {name}: it answers {want}", status == want, (status, got["text"]))
                check(f"{width} px, {name}: the header is drawn", got["header"], got["text"])
                check(f"{width} px, {name}: no connection notice is up while it is measured", not got["notice"], got["text"])
                check(f"{width} px, {name}: nothing sits against the top of the window",bool(got["first"]) and got["first"][0] >= GAP, got["first"])
                check(f"{width} px, {name}: no sideways scroll", got["sideways"] <= 0, got["sideways"])
                return got

            answer = page.goto(BOARD + "/")
            look("home", answer.status, 200)
            card = page.locator('#counts a[href^="/closed"]')
            check(f"{width} px: home draws the Closed card", card.count() == 1, card.count())
            if card.count() == 1:
                with page.expect_navigation() as moved:
                    card.click()
                look("closed", moved.value.status, 200)
            answer = page.goto(BOARD + "/closed?board=main")      # the server's own board, which this member is not on
            got = look("refused", answer.status, 404)
            check(f"{width} px, refused: a way back to `/`", got["home"], got["text"])
            check(f"{width} px: no script error", not errors, errors[:3])
            context.close()
        side_panel(boards, browser)
        walk_menu(boards, browser)
        narrow_cards(boards, browser)
        own_board_rows(boards, browser)
        browser.close()
    print(f"\n{len(fails)} failed", flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
