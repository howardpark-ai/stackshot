"""Scenario test for the rules of the board-home look check (tests/_home_look_rules.py; the browser check that runs them is tests/home_look_check.py, in CI's `home-look` workflow). A browser is not needed here.

Two halves, over the real renderer (the real server on a loopback port, two boards, the Korean test locale of tests/_home_look.py):
  * the page as the server draws it, for every rendering the check opens (all, one board, a combination, a board's page, its bare address, a person on one board), passes every rule that can be read from the markup;
  * for each defect the board home has had (an empty region under the chips, a repeated stats line, a board id twice in a row's id, a title and a chip that disagree, English on a Korean page, a bare board path that is "not found",
    a Done chip with no fill), the real page with that one defect put back is flagged by the rule that names it, and the same rule is quiet on the real page.

    tests/run-suite home_look_rules        -> exit 0 / 1"""
import os, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _home_look as HL
import _home_look_rules as R

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""), flush=True)


def flagged(problems, rule):
    return [p for p in problems if p.startswith(f"[{rule}]")]


env = HL.start()
try:
    import httpx
    from stackshot.web import i18n
    ASKED = set()       # the keys the pages ask of the Korean catalog while they are drawn (a key the file lacks is asked for too: that is how a page falls back to English)

    class _Asked(dict):
        def get(self, k, d=None): ASKED.add(k); return dict.get(self, k, d)
        def __contains__(self, k): ASKED.add(k); return dict.__contains__(self, k)
    _load = i18n.load
    i18n.load = lambda code, folder=None: (lambda g: _Asked(g) if g is not None and code != i18n.DEFAULT else g)(_load(code, folder))
    client = httpx.Client(base_url=env.base, follow_redirects=False, timeout=20)

    def get(path, who=HL.ADA, follow=False):
        ck = env.cookie(who); client.cookies.clear(); client.cookies.set(ck["name"], ck["value"])
        return client.request("GET", path, headers=HL.NAV, follow_redirects=follow)

    def opened(markup):      # the menu as a person sees it once opened
        return markup.replace('<dialog id="logout-dialog"', '<dialog id="logout-dialog" open')

    ENGLISH = HL.english()
    other = HL.other_board_section      # another board's rows are drawn by that board's server, in its words
    check("the Korean values are real: fifteen keys of the catalog, each different from its English text, and a field only in the age words of a card and the confirmed row (age.*, home.confirmed, a template the page fills, so the rule below cannot match its text whole)", len(HL.KOR) == 15 and len(ENGLISH) == 15 and all("{" not in v for k, v in HL.KOR.items() if not k.startswith(("age.", "home.confirmed"))), (HL.KOR, ENGLISH))

    # ---------------------------------------------------------------- the real page, every rendering
    pages = {}
    for name, who, path, named in HL.SCOPES:
        r = get(path, who, follow=True)
        check(f"{name}: {path} answers a page (200 after its redirects)", r.status_code == 200 and "<title>" in r.text, (r.status_code, r.text[:120]))
        pages[name] = (r.text, who, named)
    i18n.load = _load
    SHOWN = sorted(k for k in ASKED if not k.startswith("js."))      # js.*: the words a page script says after an action; the rest is what the page draws or its panel and fold labels carry
    check("the Korean values cover every key the home page asks of the catalog in every rendering (a gap shows as English on the Korean page: count cards, headings, the search box, ages)", len(SHOWN) > 100 and not [k for k in SHOWN if k not in HL.KOR],
          [k for k in SHOWN if k not in HL.KOR])
    good, counts = i18n.validate(HL.KOR)
    check("the Korean values are all accepted by the catalog's own check (no unknown key, no field the English text lacks)", counts["unknown"] == 0 and counts["refused"] == 0 and len(good) == len(HL.KOR), counts)
    check("the page is drawn in Korean (lang=ko, the Korean title and chip)", all('<html lang="ko">' in t for t, _w, _n in pages.values()) and HL.KOR["boards.all"] in pages["all"][0], pages["all"][0][:300])
    check("the pages are the real renderer's: the other board's section comes from its own server's rows", ("home-rows",) in [(o[0],) for o in env.opens] and 'data-fold="home.your-move.sidekick"' in pages["all"][0] and "sidekick#a2" in pages["all"][0], env.opens[:2])
    for name, (markup, who, named) in pages.items():
        root = R.parse(opened(markup))
        for rule, found in (("empty-region", R.empty_regions(root)), ("repeated-text", R.repeated_text(root)), ("setting-agrees", R.settings_agree(root, named)), ("untranslated", R.untranslated(root, ENGLISH, other))):
            check(f"{name}: the real page passes {rule}", not found, found[:4])
        check(f"{name}: the header's links are found", len(R.header_links(root)) >= 3, R.header_links(root))
        check(f"{name}: the real page has the pieces the rules read (a title, chips with one marked, the Log out icon with its Korean label, a dialog with the Korean question and buttons)",
              root.first("header.top").first(".site") is not None and root.first("nav.bchips") is not None and len(R._selected_chips(root)) >= 1
              and root.first("button.lbtn") is not None and root.first("button.lbtn").attrs.get("aria-label") == root.first("button.lbtn").attrs.get("title") == HL.KOR["boards.signout"]
              and R.vtext(root.first("#logout-q")) == HL.KOR["boards.logout.ask"] and R.vtext(root.first("#logout-cancel")) == HL.KOR["boards.logout.cancel"] and R.vtext(root.first("#logout-confirm")) == HL.KOR["boards.signout"], name)
    for name in ("all", "two", "one"):
        check(f"{name}: the title is `stackshot: <ada's display name>`, never her address, and nothing else (no board name), the one marked chip is the page's selection", R.vtext(R.parse(pages[name][0]).first("header.top").first(".acct-n")) == f"stackshot: {HL.ADA_NAME}" and "<title>stackshot: " + HL.ADA_NAME + "</title>" in pages[name][0] and HL.ADA not in R.vtext(R.parse(pages[name][0]).first("header.top")) and HL.ADA not in re.search(r"<title>.*?</title>", pages[name][0]).group(0) and R._selected_chips(R.parse(pages[name][0])), name)
    check("the board rows carry the board's name before the number, once (harbor#a2, sidekick#a2)", "harbor#a2" in pages["all"][0] and "sidekick#a2" in pages["all"][0] and not re.search(r"(\w+)#\1#", pages["all"][0]))

    check("the person on both boards has Done chips on the real page (the own board's and the other's), the rule's input", all(R.parse(pages[n][0]).find("button.b.done") for n in ("all", "two", "board", "bare")), [len(R.parse(pages[n][0]).find("button.b.done")) for n in pages])

    # links: the real server answers every link of the header, the chips and the menu; the other board's address is the edge's
    links = {}
    for name, (markup, who, named) in pages.items():
        links[name] = R.header_links(R.parse(markup))
    base_url = env.base

    def local(h):
        return h.startswith("/") and not h.startswith("//")

    def real_fetch(who):
        def f(h):
            if HL.edge(h):
                return 200      # the edge's route: another server answers it
            return get(h, who, follow=True).status_code
        return f
    for name, (markup, who, named) in pages.items():
        found = R.links_resolve(R.with_bare(links[name]), real_fetch(who), local)
        check(f"{name}: every link of the header, the chips and the menu (and the bare form of a board's address) is a page", not found, found[:4])

    # ---------------------------------------------------------------- (6) the bare address is a page, on the real server
    r = get("/harbor"); r2 = get("/harbor/")
    check("(6) /harbor, the bare address, and /harbor/ both redirect to the board's place in the one home, /?board=harbor (not 'not found')", r.status_code == 302 and r2.status_code == 302 and r.headers["location"] == r2.headers["location"] == "/?board=harbor", (r.status_code, r2.status_code, r.headers.get("location"), r2.headers.get("location")))

    # ---------------------------------------------------------------- the defects put back, one at a time, on the real page
    allp, who_all, _ = pages["all"]
    solo, who_solo, _ = pages["solo-board"]

    # (1) an empty div.bnote under the chips
    bad = allp.replace("</nav></header>", '</nav><div class="bnote"></div></header>', 1)
    check("(1) an empty div.bnote under the chips is not in the real page, and is flagged when put in", bad != allp and not R.empty_regions(R.parse(allp)) and flagged(R.empty_regions(R.parse(bad)), "empty-region") and "bnote" in " ".join(R.empty_regions(R.parse(bad))), R.empty_regions(R.parse(bad)))
    layout_bad = [{"tag": "div", "cls": "bnote", "path": "header.top > div.bnote", "text": "", "kids": 0, "w": 1200.0, "h": 18.0, "mv": 8.0, "painted": False, "media": False}]
    layout_ok = [{"tag": "div", "cls": "hbar", "path": "header.top > div.hbar", "text": "stackshot", "kids": 3, "w": 1200.0, "h": 40.0, "mv": 0.0, "painted": False, "media": False},
                 {"tag": "div", "cls": "rule", "path": "main > div.rule", "text": "", "kids": 0, "w": 1200.0, "h": 1.0, "mv": 0.0, "painted": True, "media": False},
                 {"tag": "h1", "cls": "sr", "path": "main > h1.sr", "text": "title", "kids": 1, "w": 1.0, "h": 1.0, "mv": 0.0, "painted": False, "media": False}]
    check("(1) by layout: an empty block that takes room is flagged; a painted rule, a screen-reader line and a block with words are not", flagged(R.empty_by_layout(layout_bad), "empty-region") and not R.empty_by_layout(layout_ok), R.empty_by_layout(layout_bad + layout_ok))
    collapsed = [{"tag": "section", "cls": "bsec", "path": "main > section.bsec", "text": "3 Your move", "kids": 2, "w": 1200.0, "h": 0.0, "mv": 0.0, "painted": False, "media": False}]
    check("(1) by layout: a block with children and words that renders with no height is flagged", flagged(R.empty_by_layout(collapsed), "empty-region"), R.empty_by_layout(collapsed))

    # (2) the stats line under `all`, drawn twice
    stats = '<p class="bstat">6 Your move, 4 On agent, 0 Queued, 2 Waiting, 2 Closed</p>'
    bad = allp.replace("</nav></header>", "</nav></header>" + stats + stats, 1)
    check("(2) a stats line drawn twice under the header is flagged, once is not", flagged(R.repeated_text(R.parse(bad)), "repeated-text") and not R.repeated_text(R.parse(allp.replace("</nav></header>", "</nav></header>" + stats, 1))), R.repeated_text(R.parse(bad)))
    bad = allp.replace("</nav></header>", "</nav></header>" + '<ul><li>one</li></ul>' * 2, 1)
    check("(2) short words repeated (counts, one-word rows) are not a repeated line", not R.repeated_text(R.parse(bad)), R.repeated_text(R.parse(bad)))

    # (3) the board id twice in a row's title
    bad = allp.replace('<span class="ir-id">harbor#a2</span>', '<span class="ir-id">harbor#harbor#a2</span>', 1)
    check("(3) harbor#harbor#a2 in a row's title is flagged", bad != allp and any("harbor#harbor#" in p for p in flagged(R.repeated_text(R.parse(bad)), "repeated-text")), R.repeated_text(R.parse(bad)))

    # (4) the title and the chips of one setting, and the menu's mark
    bad = solo.replace('</span></a></p>', '</span></a><span class="btag">harbor</span></p>', 1)
    check("(4a) a board tag in the header, whose title names no board, is flagged", bad != solo and any("a board tag" in p for p in R.settings_agree(R.parse(bad), False)), R.settings_agree(R.parse(bad), False))
    bad = allp.replace(f'stackshot: <span class="acct-e">{HL.ADA_NAME}</span></a>', "harbor</a>", 1)
    check("(4b) a title that names a board, not `stackshot: <name>`, is flagged", bad != allp and any("the title says" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))
    bad = allp.replace(f"stackshot: <span class=\"acct-e\">{HL.ADA_NAME}</span>", f"stackshot: <span class=\"acct-e\">{HL.ADA}</span>", 1)
    check("(4b) an email address in the header title is flagged", bad != allp and any("email addresses are shown" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))
    row = '<a class="bmi cur" role="menuitem" aria-current="true" href="/harbor/"><span class="bmn">harbor</span><span class="bmc" aria-hidden="true">&#10003;</span></a>'
    bad = allp.replace("</header>", '<div class="bmenu" role="menu">' + row + "</div></header>", 1)
    check("(4c) a menu row with a check mark on a board while the chips mark another is flagged", bad != allp and any("mark of a selected board in the header" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))
    bad = allp.replace('<a class="bchip" href="/" aria-current="page">', '<a class="bchip" href="/">', 1)
    check("(4d) chips with none marked is flagged", any("no chip is marked" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))

    # (5) English left on the Korean page
    ko_out = HL.KOR["boards.signout"]
    bad = opened(allp).replace(f'id="logout-confirm">{ko_out}</button>', 'id="logout-confirm">Log out</button>', 1)
    check("(5) `Log out` on the confirm button of a Korean page dialog is flagged", bad != opened(allp) and any("'Log out'" in p for p in R.untranslated(R.parse(bad), ENGLISH, other)), R.untranslated(R.parse(bad), ENGLISH, other))
    bad = opened(allp).replace(f'aria-label="{ko_out}"', 'aria-label="Log out"', 1)
    check("(5) an English accessible label (Log out) on the icon is flagged", bad != opened(allp) and any("aria-label" in p for p in R.untranslated(R.parse(bad), ENGLISH, other)), R.untranslated(R.parse(bad), ENGLISH, other))
    bad = allp.replace(f'">{HL.KOR["boards.all"]}</a>', '">all</a>', 1)
    check("(5) the English `all` for a chip is flagged", bad != allp and R.untranslated(R.parse(bad), ENGLISH, other), R.untranslated(R.parse(bad), ENGLISH, other))
    check("(5) text that is not a control (an item's own title) is never judged", not R.untranslated(R.parse('<ul><li><span>Log out</span></li></ul>'), ENGLISH, other))

    # (6) a bare address that is not found: the fetch says 404, the rule names the link
    def fetch_404_bare(h):
        return 404 if h == "/harbor" else 200
    found = R.links_resolve(R.with_bare([("a.bchip", "/harbor/")]), fetch_404_bare, local)
    check("(6) a bare /harbor that answers 404 is flagged by link-resolves, and /harbor/ alone is not", len(found) == 1 and "'/harbor'" in found[0] and not R.links_resolve([("a.bchip", "/harbor/")], fetch_404_bare, local), found)
    check("(6) a link that leaves the site is flagged", flagged(R.links_resolve([("a", "https://example.org/x")], lambda h: 200, local), "link-resolves"))

    # (7) the Done chip's fill
    good_light = {"who": "button.b.main", "bg": "rgb(173, 70, 8)", "fg": "rgb(255, 255, 255)", "ground": "rgb(250, 250, 248)"}
    good_dark = {"who": "button.b.main", "bg": "rgb(240, 160, 106)", "fg": "rgb(31, 31, 33)", "ground": "rgb(22, 22, 23)"}
    check("(7) the shipped orange Done chip passes in both palettes", not R.accent_fills([good_light], "light") and not R.accent_fills([good_dark], "dark"), (R.accent_fills([good_light], "light"), R.accent_fills([good_dark], "dark")))
    check("(7) a Done chip with a clear fill is flagged", flagged(R.accent_fills([{**good_light, "bg": "rgba(0, 0, 0, 0)"}], "light"), "accent-fill"))
    check("(7) a fill that is the page's ground, a grey fill and a label that does not read are flagged",
          flagged(R.accent_fills([{**good_light, "bg": "rgb(250, 250, 248)"}], "light"), "accent-fill") and flagged(R.accent_fills([{**good_dark, "bg": "rgb(90, 90, 92)"}], "dark"), "accent-fill")
          and any("4.5" in p for p in R.accent_fills([{**good_light, "fg": "rgb(230, 150, 90)"}], "light")))
    check("(7) a disabled Done chip is the flat grey in the dark theme (not flagged), and still has to be orange in the light one",
          not R.accent_fills([{**good_dark, "bg": "rgb(42, 42, 44)", "disabled": True}], "dark") and flagged(R.accent_fills([{**good_light, "bg": "rgb(90, 90, 92)", "disabled": True}], "light"), "accent-fill")
          and flagged(R.accent_fills([{**good_dark, "bg": "rgb(42, 42, 44)"}], "dark"), "accent-fill"))
    slot = allp.replace("</nav></header>", '</nav><div class="attach-chips"></div><div class="other"></div></header>', 1)
    check("(1) the empty file-chips slot is not flagged by the markup rule (the layout rule holds that it takes no room), any other empty block still is",
          slot != allp and len([p for p in R.empty_regions(R.parse(slot)) if "attach-chips" in p]) == 0 and any("div.other" in p for p in R.empty_regions(R.parse(slot))))
    check("(1) by layout: an empty file-chips slot that keeps its 8px margin is flagged",
          flagged(R.empty_by_layout([{"tag": "div", "cls": "attach-chips", "path": "form.hanswer > div.attach-chips", "text": "", "kids": 0, "w": 300.0, "h": 0.0, "mv": 8.0, "painted": False, "media": False}]), "empty-region"))
    check("(7) no Done chip on the page is flagged (a page with none checks nothing)", flagged(R.accent_fills([], "light"), "accent-fill"))
    check("(7) color() reads rgb, rgba and color(srgb ...)", R.color("rgb(1, 2, 3)") == (1.0, 2.0, 3.0, 1.0) and R.color("rgba(1, 2, 3, 0.5)")[3] == 0.5 and R.color("color(srgb 1 0 0 / 0.25)") == (255.0, 0.0, 0.0, 0.25))
    check("a rule's problem line starts with its name and names the element", all(p.startswith("[") and "] " in p for p in R.empty_regions(R.parse('<div class="x"></div>'))) and "div.x" in R.empty_regions(R.parse('<div class="x"></div>'))[0])
finally:
    env.stop()
print(("ok" if not fails else "FAILED") + f": home look rules, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
