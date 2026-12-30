"""The board home's rows: the four lists grouped by scope, the rules its look check holds a rendering to and the language of the kept rows.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite home_rows  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_home_groups():
    """Scenario test for the home page's foldable scope subsections (Board.scope_groups, Board.scope_sections and Board.home_section in ui/render_home.py, with ui/groups.py) — fixture data, no live store, no network, no server.

Each of the home page's four lists (Your move, On agent, Queued for release, Waiting) draws its rows in one group per scope, under the scope's name and row count (the Closed page's
h3.iscope heading), the scopes in [project_scopes] order (work, home, ops here), a row's scope the Closed page's (Board.landed_scope). Covers:

  * the order: the groups come out work, home, ops whatever order the rows were created or sorted in, in every one of the four lists;
  * the scope of a row is landed_scope's: the project's scope (its org, its key prefix), a row with no project in the default scope (home);
  * a scope with no rows in a list draws no heading; a list with no rows at all keeps its one empty line and draws no heading;
  * each list keeps its own sort inside a subsection (Your move and On agent oldest first, Waiting by end date), and the order of the home_pairs lists is untouched;
  * the count in a subsection heading is the number of its rows, and the subsection counts of a list add up to the list's own count (the list's heading, the count cards and board.md are unchanged);
  * a row whose scope is not one of the configured scopes is not dropped: it sits in a last subsection under the scope's own name;
  * which lists start open is as it was (Your move and Queued for release); a project page's lists are not grouped by scope;
  * each subsection is a native <details> (no script of its own): its summary holds the h3.iscope with the scope's name and the row count, it renders open (also inside a list that starts closed), each has its own data-fold key
    (the list and the scope, unique on the page: the live swap matches folds by it), and the page's one fold script (render._FOLD_JS) remembers each subsection's state per browser under its key (tests/fold_memory_scenario.py).

    tests/run-suite home_rows        → exit 0 / 1"""
    import datetime, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _env
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="homescopetest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())   # the example instance: scopes work, home, ops (default home); "ops/" is the ops scope
    _env.write(tmp, toml, prefixes=True, person=True, rulebook=False)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    ZONE = datetime.timezone(datetime.timedelta(hours=4))      # the pinned instance timezone, Asia/Dubai: UTC+4, no DST
    NOW = datetime.datetime(2026, 10, 27, 10, 0, tzinfo=ZONE); now = NOW.timestamp()
    H, D = 3600.0, 86400.0
    day = lambda n: (NOW + datetime.timedelta(days=n)).strftime("%Y-%m-%d")
    S1, S2 = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({S1: {"name": "home-front", "machine": "a", "seen": now, "url": ""}, S2: {"name": "team-back", "machine": "a", "seen": now, "url": ""}}))
    def page(name, org, agents): return {"title": name.title(), "name": name.title(), "org": org, "tags": [], "type": "project", "session": agents[0], "status": "active", "board": [], "board_open": 0, "agents": {a: "builds" for a in agents}}
    PAGES = {"projects/dsl": page("dsl", "work", ["home-front"]), "projects/hmp": page("hmp", "home", ["home-front"]), "ops/box": page("box", "home", ["home-front"]), "projects/odd": page("odd", "home", ["home-front"])}
    (T / "store/projects.json").write_text(json.dumps({"pages": PAGES}))
    for k in PAGES: (T / "brain" / (k + ".md")).parent.mkdir(parents=True, exist_ok=True); (T / "brain" / (k + ".md")).write_text(f"---\ntitle: {k}\n---\n\n# {k}\n")
    (T / "store/next-id").write_text("900")
    def item(i, subject, project, age, owner=S2, **meta):
        meta = {"owner": owner, "next": "team-back: do the thing", **meta}
        if meta.get("hold") and not meta.get("needs"): meta.setdefault("mover", owner)
        if project: meta["project"] = project
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                        "confirmed": now - age, "metadata": meta}))
    ASK = "Decide: ship the thing? · Recommend: yes · Stakes: low · By: Fri"
    # Your move (oldest first): created ops, home, work, so the scope order cannot come from creation order; the ages put the work rows 1 day, 3 days
    YM = lambda i, sj, pj, age: item(i, sj, pj, age, owner=S1, needs=["decision"], ask=ASK, next="Oliver: answer the ask")
    YM(1, "[home] ym ops", "ops/box", 9 * D); YM(2, "[home] ym home old", "projects/hmp", 8 * D); YM(3, "[work] ym work young", "projects/dsl", 1 * D)
    YM(4, "[work] ym work old", "projects/dsl", 5 * D); YM(5, "[home] ym no project", "", 6 * D); YM(6, "[home] ym home young", "projects/hmp", 2 * D)
    # On agent: no row in ops, so no ops heading
    item(10, "[home] ag home", "projects/hmp", 3 * D, needs=["team-back"]); item(11, "[work] ag work old", "projects/dsl", 4 * D, needs=["team-back"]); item(12, "[work] ag work young", "projects/dsl", 1 * D, needs=["team-back"])
    # Waiting (by end date): home row ends first overall, a work row later, an ops row last
    item(20, "[home] wt home", "projects/hmp", 1 * D, hold=True, wake=day(1), wait_basis={"text": "the vendor ships on " + day(1), "wake": day(1), "by": "team-back", "at": now - D}, next="team-back: review")
    item(21, "[work] wt work late", "projects/dsl", 1 * D, hold=True, wake=day(9), wait_basis={"text": "the vendor ships on " + day(9), "wake": day(9), "by": "team-back", "at": now - D}, next="team-back: review")
    item(22, "[work] wt work early", "projects/dsl", 1 * D, hold=True, wake=day(3), wait_basis={"text": "the vendor ships on " + day(3), "wake": day(3), "by": "team-back", "at": now - D}, next="team-back: review")
    item(23, "[home] wt ops", "ops/box", 1 * D, hold=True, wake=day(5), wait_basis={"text": "the vendor ships on " + day(5), "wake": day(5), "by": "team-back", "at": now - D}, next="team-back: review")
    # Queued for release (empty until a pull request is queued, below): two agent items, one work and one ops
    item(30, "[work] rel work", "projects/dsl", 2 * D, needs=["team-back"]); item(31, "[home] rel ops", "ops/box", 3 * D, needs=["team-back"])
    # the unknown-scope row
    item(40, "[home] odd one", "projects/odd", 6 * D, needs=["team-back"])

    fails, ran = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    logging.disable(logging.INFO)
    from stackshot.web.ui import render
    from stackshot.web import home

    def board(queued=()):
        b = render.Board(str(T / "store"), now=NOW)
        b.provision = [("home-box", True)]
        b._rel_ids = set(queued)                  # the release queue is the script's, not under test: the ids that sit in Queued for release
        return b
    def section(h, sid):
        i = h.find(f'<section id="{sid}">'); return h[i:h.find("</section>", i)] if i >= 0 else ""
    def tree(sec):
        """[(scope, count, [item ids])] of one list's subsections, in page order."""
        return [(m.group(1), int(m.group(2)), re.findall(r'id="task-a-(\d+)"', m.group(3)))
                for m in re.finditer(r'<details class="fold sfold hscope" data-fold="[^"]+" open><summary><h3 class="iscope">(.*?) <span class="count">(\d+)</span></h3></summary>(.*?)</ul></details>', sec, re.S)]
    def ids(sec): return re.findall(r'<li class="irow hrow" id="task-a-(\d+)" data-st="[a-z]+">', sec)
    def heads(sec): return re.findall(r'<h3 class="iscope">(.*?) <span', sec)
    def list_count(sec): return int(re.search(r'<h2>[^<]*<span class="count">(\d+)</span></h2>', sec).group(1))

    b = board(queued={"a30", "a31"}); h = b.html()
    YMs, AWs, RLs, WLs = (section(h, s) for s in ("your-move", "agents-at-work", "queued-release", "waiting-list"))
    check("setup: the four lists hold what the fixtures say", sorted(ids(YMs)) == ["1", "2", "3", "4", "5", "6"] and sorted(ids(WLs)) == ["20", "21", "22", "23"], (ids(YMs), ids(WLs)))

    # ---- the order, and the scope of each row ----
    check("Your move: the subsections come work, home, ops (not the rows' creation or age order); home holds the project hmp and the row with no project (the default scope), ops the ops/ page",
          [t[0] for t in tree(YMs)] == ["work", "home", "ops"] and {t[0]: set(t[2]) for t in tree(YMs)} == {"work": {"3", "4"}, "home": {"2", "5", "6"}, "ops": {"1"}}, tree(YMs))
    check("Waiting: work, home, ops", [t[0] for t in tree(WLs)] == ["work", "home", "ops"], tree(WLs))
    check("the order is the config's order, read as the Closed page reads it (projects.scopes), not a list in the render code", __import__("stackshot.projects.projects", fromlist=["_"]).scopes() == ["work", "home", "ops"])

    # ---- the empty cases ----
    check("On agent: a scope with no row draws no heading (no ops here); the others come in order", tree(AWs) and [t[0] for t in tree(AWs)] == ["work", "home"] and heads(AWs) == ["work", "home"], tree(AWs))
    check("Queued for release: work then ops, no home heading", [t[0] for t in tree(RLs)] == ["work", "ops"] and heads(RLs) == ["work", "ops"], tree(RLs))
    check("the release rows left On agent (the two lists are disjoint, the rows are in one of them)", not (set(ids(RLs)) & set(ids(AWs))) and set(ids(RLs)) == {"30", "31"}, (ids(RLs), ids(AWs)))
    e = board(); e.rows = []; e._lists = None
    EH = e.html()
    check("a list with no rows keeps its one empty line and draws no heading", all('<p class="empty">' in section(EH, s) and "<h3" not in section(EH, s) for s in ("your-move", "agents-at-work", "queued-release", "waiting-list"))
          and 'nothing waits on you' in section(EH, "your-move") and 'no release is queued' in section(EH, "queued-release"), [section(EH, s)[:200] for s in ("your-move", "queued-release")])
    check("a list with no rows has its count 0 in its heading", all(list_count(section(EH, s)) == 0 for s in ("your-move", "agents-at-work", "queued-release", "waiting-list")))
    check("a list with rows has no empty line", all('class="empty"' not in s for s in (YMs, AWs, RLs, WLs)))

    # ---- the sort inside a subsection ----
    check("Your move keeps oldest first inside a subsection: work 4 (5 days) before 3 (1 day); home 2 (8 days), 5 (6 days), 6 (2 days)",
          dict((t[0], t[2]) for t in tree(YMs)) == {"work": ["4", "3"], "home": ["2", "5", "6"], "ops": ["1"]}, tree(YMs))
    check("On agent keeps oldest first: work 11 (4 days) before 12 (1 day)", dict((t[0], t[2]) for t in tree(AWs))["work"] == ["11", "12"], tree(AWs))
    check("Waiting keeps the end-date order inside a subsection: work 22 (in 3 days) before 21 (in 9 days)", dict((t[0], t[2]) for t in tree(WLs))["work"] == ["22", "21"], tree(WLs))
    lists = b.home_lists()
    flat = lambda sec: [i for _s, _n, g in tree(sec) for i in g]
    check("the lists themselves are untouched: home_pairs keeps its sort across scopes (Your move 1, 2, 5, 4, 6, 3 by age), and the page holds the same rows in its subsections",
          [r["gid"] for r, _m in lists[home.YOUR_MOVE]] == ["a1", "a2", "a5", "a4", "a6", "a3"] and sorted(flat(YMs)) == sorted(i for i in ids(YMs)), [r["gid"] for r, _m in lists[home.YOUR_MOVE]])

    # ---- the counts ----
    check("a subsection's count is its row count, in every list", all(n == len(g) for sec in (YMs, AWs, RLs, WLs) for _s, n, g in tree(sec)), [tree(s) for s in (YMs, AWs, RLs, WLs)])
    check("the subsection counts add up to the list's count in its heading, and every row is in exactly one subsection",
          all(sum(n for _s, n, _g in tree(sec)) == list_count(sec) == len(ids(sec)) == len(set(ids(sec))) == len(flat(sec)) for sec in (YMs, AWs, RLs, WLs)), [(list_count(s), len(ids(s))) for s in (YMs, AWs, RLs, WLs)])
    check("the count cards are as before: Your move 6, On agent 4 (10, 11, 12 and the item 40 of the unknown-scope test), Queued for release 2, Waiting 4",
          [list_count(s) for s in (YMs, AWs, RLs, WLs)] == [6, 4, 2, 4] and re.findall(r'<a class="hcard[^"]*" href="[^"]+"[^>]*><b>(\d+)</b>', h)[:4] == ["6", "4", "2", "4"], re.findall(r'<b>(\d+)</b>', h))
    check("the heading text form is the Closed page's: the scope name, a space, the row count in span.count, in an h3.iscope",
          '<h3 class="iscope">work <span class="count">2</span></h3>' in YMs and '<h3 class="iscope">ops <span class="count">1</span></h3>' in YMs)

    # ---- the subject tag stays hidden ----
    check("the rows still hide the [work] / [home] subject tag (Board.bare)", "[work]" not in h.split('<main')[1].split("</main>")[0] and "[home]" not in h.split('<main')[1].split("</main>")[0])

    # ---- a scope that is not configured ----
    u = board(queued={"a30", "a31"}); orig = u.landed_scope
    u.landed_scope = lambda k: ("legacy", 3) if k == "projects/odd" else orig(k)      # a page whose scope is no longer one of [project_scopes] (rank = len(order))
    UH = u.html(); UAW = section(UH, "agents-at-work")
    check("an unknown scope's row is not dropped: it sits in a last subsection under the scope's own name, after the configured ones",
          [t[0] for t in tree(UAW)] == ["work", "home", "legacy"] and dict((t[0], t[2]) for t in tree(UAW))["legacy"] == ["40"] and "40" not in [i for t in tree(UAW)[:2] for i in t[2]], tree(UAW))
    check("the unknown scope's rows count in the list's count and the heading carries its count", list_count(UAW) == 4 == sum(n for _s, n, _g in tree(UAW)) and '<h3 class="iscope">legacy <span class="count">1</span></h3>' in UAW)
    u.landed_scope = lambda k: {"projects/odd": ("zeta", 3), "projects/hmp": ("alpha", 3)}.get(k) or orig(k)
    check("two unknown scopes come last, by name, after the configured ones", [s_ for s_, _g in u.scope_groups(u.home_lists()[home.AGENTS], row=lambda p: p[0])] == ["work", "alpha", "zeta"], [s_ for s_, _g in u.scope_groups(u.home_lists()[home.AGENTS], row=lambda p: p[0])])

    # ---- folds ----
    folds = re.findall(r'<details class="fold" data-fold="([^"]+)"( open)?>', h)
    check("which lists start open is as it was: Your move and Queued for release open, On agent and Waiting closed",
          {f for f, o in folds if o and f in ("your-move", "agents-at-work", "queued-release", "waiting-list")} == {"your-move", "queued-release"}, folds)

    # ---- the subsections fold ----
    subs = re.findall(r'<details class="fold sfold hscope" data-fold="([^"]+)"( open)?><summary>', h)
    check("every subsection is a details.fold with the h3.iscope in its summary, one per (list, scope) shown: 3 + 2 + 2 + 3 = 10 here",
          len(subs) == 10 == h.count('class="fold sfold hscope"') == h.count('<summary><h3 class="iscope">'), subs)
    check("each subsection renders open, also those inside On agent and Waiting, which start closed", all(o for _f, o in subs) and len(subs) == 10, subs)
    check("the subsections' data-fold keys are unique on the page and name the list and the scope (home.<list>.<scope>)",
          len({f for f, _o in subs}) == len(subs) and {f for f, _o in subs} >= {"home.your-move.work", "home.agents-at-work.home", "home.queued-release.ops", "home.waiting-list.work"}, [f for f, _o in subs])
    check("no subsection key is a section id (a key is one fold's remembered state: a subsection and a section never share one)", not ({f for f, _o in subs} & {f for f, _o in folds}) and all(f.count(".") >= 2 for f, _o in subs))
    check("the rows sit in a ul.ir-rows right after the summary (the project page's list shape), and the old div.hscope is gone", '</summary><ul class="ir-rows">' in YMs and 'class="hscope"' not in h)
    check("the home page's fold script remembers a subsection like any fold: it reads and writes the subsection's key (stackshot.fold.<data-fold>), so a fold lasts across a reload",
          "setItem(K+k,v)" in render._FOLD_JS and "getItem(K+k)" in render._FOLD_JS and h.count("<script>" + render._FOLD_JS + "</script>") == 1)

    # ---- the project page is not grouped ----
    PI = b.project_items("projects/dsl")[2]
    check("a project page's lists carry no scope subsections (their h3.iscope is the list's own name)", 'hscope' not in PI and "data-fold=\"project.items.your-move\"" in PI, PI[:300])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_home_look_rules():
    """Scenario test for the rules of the board-home look check (tests/_home_look_rules.py; the browser check that runs them is tests/home_look_check.py, in CI's `home-look` workflow). A browser is not needed here.

Two halves, over the real renderer (the real server on a loopback port, two boards, the Korean test locale of tests/_home_look.py):
  * the page as the server draws it, for every rendering the check opens (all, one board, a combination, a board's page, its bare address, a person on one board), passes every rule that can be read from the markup;
  * for each defect the board home has had (an empty region under the chips, a repeated stats line, a board id twice in a row's id, a title and a chip that disagree, English on a Korean page, a bare board path that is "not found",
    a Done chip with no fill), the real page with that one defect put back is flagged by the rule that names it, and the same rule is quiet on the real page.

    tests/run-suite home_rows        -> exit 0 / 1"""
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

        def opened(markup):      # the page as a person sees it (the header holds no menu or dialog to open any more)
            return markup

        ENGLISH = HL.english()
        other = HL.other_board_section      # another board's rows are drawn by that board's server, in its words
        check("the Korean values are real: more than a hundred keys, each a different text from its English one (but the language's own name, the HTTP label and the Runners name, which stay English)", len(HL.KOR) > 100 and sorted(k for k in HL.KOR if HL.KOR[k] == i18n.EN.get(k)) == ["panel.audit.http", "panel.sec.runners"], (len(HL.KOR), [k for k in HL.KOR if HL.KOR[k] == i18n.EN.get(k)]))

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
            check(f"{name}: the real page has the pieces the rules read (a title, chips with one marked, the panel button with its Korean label) and no Log out icon or dialog (the sala app's account popup has them)",
                  (root.first("header.top").first(".site") is not None or root.first("#mm-show") is not None) and root.first("nav.bchips") is not None and len(R._selected_chips(root)) >= 1
                  and root.first("button.pbtn") is not None and root.first("button.pbtn").attrs.get("aria-label") == HL.KOR["panel.button"]
                  and root.first("button.lbtn") is None and root.first("#logout-dialog") is None and root.first("#theme") is None, name)
        for name in ("all", "two", "one"):
            tab = "<title>" + ("harbor" if name == "one" else HL.KOR["boards.title"]) + " - stackshot</title>"      # one board shown names it; several name the page
            check(f"{name}: the header title is `stackshot` alone and the tab `<page or board> - stackshot`, neither with ada's name or address, the one marked chip is the page's selection", R.vtext(R.parse(pages[name][0]).first("header.top").first(".acct-n")) == "stackshot" and re.findall(r"<title>.*?</title>", pages[name][0]) == [tab] and HL.ADA not in R.vtext(R.parse(pages[name][0]).first("header.top")) and HL.ADA_NAME not in R.vtext(R.parse(pages[name][0]).first("header.top").first(".site")) and R._selected_chips(R.parse(pages[name][0])), name)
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
        bad = solo.replace('<header class="top">', '<header class="top"><span class="btag">harbor</span>', 1)
        check("(4a) a board tag in the header, whose title names no board, is flagged", bad != solo and any("a board tag" in p for p in R.settings_agree(R.parse(bad), False)), R.settings_agree(R.parse(bad), False))
        bad = allp.replace('aria-hidden="true">stackshot</a></p>', 'aria-hidden="true">harbor</a></p>', 1)
        check("(4b) a title that names a board, not `stackshot`, is flagged", bad != allp and any("the title says" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))
        bad = allp.replace('aria-hidden="true">stackshot</a></p>', f'aria-hidden="true">stackshot <span>{HL.ADA}</span></a></p>', 1)
        check("(4b) an email address in the header title is flagged", bad != allp and any("email addresses are shown" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))
        row = '<a class="bmi cur" role="menuitem" aria-current="true" href="/harbor/"><span class="bmn">harbor</span><span class="bmc" aria-hidden="true">&#10003;</span></a>'
        bad = allp.replace("</header>", '<div class="bmenu" role="menu">' + row + "</div></header>", 1)
        check("(4c) a menu row with a check mark on a board while the chips mark another is flagged", bad != allp and any("mark of a selected board in the header" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))
        bad = allp.replace('<a class="bchip" href="/" aria-current="page">', '<a class="bchip" href="/">', 1)
        check("(4d) chips with none marked is flagged", any("no chip is marked" in p for p in R.settings_agree(R.parse(bad), True)), R.settings_agree(R.parse(bad), True))

        # (5) English left on the Korean page
        ko_btn = HL.KOR["panel.button"]
        bad = opened(allp).replace(f'aria-label="{ko_btn}"', 'aria-label="Summary panel"', 1)
        check("(5) an English accessible label (Summary panel) on the panel button is flagged", bad != opened(allp) and any("aria-label" in p for p in R.untranslated(R.parse(bad), ENGLISH, other)), R.untranslated(R.parse(bad), ENGLISH, other))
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


def part_home_rows_lang():
    """Scenario test for the language of the kept home rows (stackshot/web/home_rows.py `read`): the rows are drawn in the language of the request that draws them and kept for CACHE_SECONDS, so the
copy kept for one language must never be handed to a request that reads another. The all-boards page (web/all_boards.py) asks for the board's own rows in the signed-in person's language, and the
front door's read (routes/door_home.py) asks for the same viewer's rows in the language of its own request; before the copy was kept per language as well, whichever drew first in a 5 s window
decided the Done chip's words (and every other word of the rows) for the other: a Korean page showed `Done`.

  1  the same viewer read in English and then in Korean, inside the cache time: each gets its own language's words, and a second read in each is the kept copy (drawn once per language)
  2  the other order (Korean first) gives the same
  3  a viewer's copy and another viewer's copy stay apart, and `clear()` drops every language's copy
  4  a read that arrives while the same rows are being drawn waits for that draw; one that arrives after `clear()` gets a newer draw, and a failed draw fails the reads that waited for it
  5  a write with no answer in it (the publish a write calls, an item file written by the store or the GitHub sync) ends the kept copy and the joining of a draw under way
  6  readers of a draw slower than a second take it; after HUNG_SECONDS one reader replaces a stuck draw, the others take the new one, and later readers do not wait on the stuck one
  7  writes and reads that keep landing during a draw share one queued draw: never two draws at once, and every one of them gets rows drawn after its write
  8  a draw that always raises: the waiting reads share its failure, one draw in all
  9  a stuck draw with a draw queued behind it: the queued one takes its place
  10 a read waiting on the stuck draw, itself the one to give it up, goes to the queued draw at once and not after another HUNG_SECONDS

    tests/run-suite home_rows      -> exit 0 / 1"""
    import json, os, re, sys, pathlib, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _env
    tmp = _scratch.mkdtemp(prefix="home-rows-lang-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = _instance.set_person(toml, "ada")
    assert re.search(r"(?m)^# locale_dir = ", toml), "the example config has no locale_dir line to turn on"
    toml = re.sub(r'(?m)^# locale_dir = "[^"]*"', f'locale_dir = "{tmp}/locales"', toml, count=1)
    _env.write(tmp, toml, rulebook=False)
    (T / "locales").mkdir()
    KO_DONE = chr(0xC644) + chr(0xB8CC)      # the Korean word for Done, written by code point: no file of the repository holds a Hangul letter
    (T / "locales/ko.json").write_text(json.dumps({"home.step_done": KO_DONE}, ensure_ascii=True), encoding="utf-8")
    sys.path.insert(0, STACK)

    from stackshot.web import home_rows as _rows, i18n as _i18n

    ran, fails = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)

    drawn = []
    def fake_draw(viewer, page=1, closed_rows=True, cards=True):
        """What `_draw` does with the language: the Done chip's words are the request's, here and now."""
        drawn.append((viewer, _i18n.current()))
        return {"v": _rows.VERSION, "chip": _i18n.t("home.step_done"), "viewer": viewer}
    _rows._draw = fake_draw
    _rows.ASKED_SECONDS = 0      # this part counts its reads' draws: no key is redrawn on its own (home_rows_newest)

    def read(viewer, lang):
        with _i18n.use(lang):
            return _rows.read(viewer)

    check("0 the Korean catalog loads, so the check below is about the cache and not a missing catalog", _i18n.t("home.step_done", "ko") == KO_DONE and _i18n.t("home.step_done", "en") == "Done", _i18n.t("home.step_done", "ko"))

    # 1 English first, then Korean, inside the cache time
    _rows.clear(); drawn.clear()
    en1, ko1 = read("", "en"), read("", "ko")
    check("1 English then Korean: the English read says Done", en1["chip"] == "Done", en1)
    check("1 English then Korean: the Korean read is not the English copy", ko1["chip"] == KO_DONE, ko1)
    en2, ko2 = read("", "en"), read("", "ko")
    check("1 a second read in each language is its kept copy (no new draw)", en2 is en1 and ko2 is ko1 and len(drawn) == 2, drawn)

    # 2 Korean first
    _rows.clear(); drawn.clear()
    ko3, en3 = read("", "ko"), read("", "en")
    check("2 Korean then English: each reads its own words", (ko3["chip"], en3["chip"]) == (KO_DONE, "Done"), (ko3, en3))

    # 3 viewers stay apart; clear drops every language's copy
    _rows.clear(); drawn.clear()
    a_en, b_en, a_ko = read("ada", "en"), read("bea", "en"), read("ada", "ko")
    check("3 each viewer and language has its own copy", (a_en["viewer"], b_en["viewer"], a_ko["viewer"], a_en["chip"], a_ko["chip"]) == ("ada", "bea", "ada", "Done", KO_DONE), (a_en, b_en, a_ko))
    _rows.clear(); drawn.clear()
    read("ada", "en"); read("ada", "ko")
    check("3 clear() drops each language's copy: the next reads draw again", len(drawn) == 2, drawn)

    # 4 reads that overlap a draw
    import threading
    began, go = threading.Semaphore(0), threading.Event()
    fail_first, first_only = [], []
    def held_draw(viewer, page=1, closed_rows=True, cards=True):
        drawn.append((viewer, _i18n.current()))
        n = len(drawn)
        began.release()
        if n == 1 or not first_only:
            go.wait(10)
        if fail_first and n == 1:
            raise RuntimeError("draw failed")
        return {"v": _rows.VERSION, "n": n}
    _rows._draw = held_draw

    def overlapping(between=lambda: None):
        """A read, then a second one begun while the first is still drawing: what each got."""
        _rows.clear(); drawn.clear(); go.clear()
        while began.acquire(blocking=False):
            pass
        got = [None, None]
        def run(i):
            try:
                got[i] = read("", "en")
            except RuntimeError as e:
                got[i] = str(e)
        first, second = (threading.Thread(target=run, args=(i,), daemon=True) for i in (0, 1))
        first.start(); began.acquire(timeout=10)
        between()
        second.start()
        second.join(0.3)
        go.set(); first.join(10); second.join(10)
        return got

    a, b = overlapping()
    check("4 a second read during a draw waits for it: one draw, both get its rows", len(drawn) == 1 and a is not None and b is a, (drawn, a, b))
    a, b = overlapping(between=_rows.clear)
    check("4 a read begun after clear() does not take the older draw", len(drawn) == 2 and (a["n"], b["n"]) == (1, 2), (drawn, a, b))
    check("4 and the newer draw is the copy kept", read("", "en") is b and len(drawn) == 2, drawn)
    from stackshot.web.board_home import _board_home_drop
    _board_home_drop()
    c = read("", "en")
    check("4 the drop of the kept home (a write) drops the kept rows too", c is not b and len(drawn) == 3, (drawn, b, c))
    a, b = overlapping(between=_board_home_drop)
    check("4 a read begun after the drop does not take the older draw", len(drawn) == 2 and (a["n"], b["n"]) == (1, 2), (drawn, a, b))
    fail_first.append(True)
    a, b = overlapping()
    check("4 a failed draw fails the read that waited for it too, without a second draw", a == b == "draw failed" and len(drawn) == 1, (drawn, a, b))
    check("4 and the next read draws again", read("", "en") == {"v": _rows.VERSION, "n": 2}, drawn)
    fail_first.clear()

    import threading as _th, types
    from stackshot.core import store as _store
    from stackshot.github import ghsync as _gh
    from stackshot.web import publish as _pub
    _pub._PUB_TIMER = types.SimpleNamespace(is_alive=lambda: True)      # a publish is already scheduled: _publish() does its in-process part only
    for what, write in (("the publish a write calls", _pub._publish),
                        ("an item file the store writes", lambda: _store._write_item(T / "w.json", {})),
                        ("an item file the GitHub sync writes", lambda: _gh._write_item(T / "w.json", {}))):
        a, b = overlapping(between=write)
        check(f"5 {what}: a read after it does not take the older draw", len(drawn) == 2 and (a["n"], b["n"]) == (1, 2), (drawn, a, b))
        write()
        read("", "en")
        check(f"5 {what}: the kept copy is drawn again", len(drawn) == 3, drawn)

    def many(first_hold, waiters=8):
        """A read whose draw is held, then `waiters` reads of the same rows: (the first reader's thread, what the waiters got) after `first_hold` seconds."""
        _rows.clear(); drawn.clear(); go.clear()
        while began.acquire(blocking=False):
            pass
        got = []
        stuck = _th.Thread(target=read, args=("", "en"), daemon=True); stuck.start(); began.acquire(timeout=10)
        ts = [_th.Thread(target=lambda: got.append(read("", "en")), daemon=True) for _ in range(waiters)]
        for t in ts:
            t.start()
        stuck.join(first_hold)
        return stuck, ts, got

    first_only.append(True)
    stuck, ts, got = many(1.5)      # a draw slower than a second, as a busy server's is
    go.set(); stuck.join(10)
    for t in ts:
        t.join(10)
    check("6 readers of a slow draw all take it: one draw", len(drawn) == 1 and len(got) == 8 and all(g is got[0] for g in got), (len(drawn), got[:2]))

    wait, _rows.HUNG_SECONDS = _rows.HUNG_SECONDS, 0.2
    stuck, ts, got = many(0)
    for t in ts:
        t.join(5)
    check("6 readers of a stuck draw: one of them replaces it after HUNG_SECONDS, the others take that one", stuck.is_alive() and len(drawn) == 2 and got == [{"v": _rows.VERSION, "n": 2}] * 8, (len(drawn), got[:2]))
    third = read("", "en")
    check("6 and the next reader does not wait on the stuck one", stuck.is_alive() and third["n"] == 2 and len(drawn) == 2, (drawn, third))
    go.set(); stuck.join(10)
    _rows.HUNG_SECONDS = wait

    def reader(got):
        def run():
            try:
                got.append(read("", "en"))
            except RuntimeError as e:
                got.append(str(e))
        t = _th.Thread(target=run, daemon=True); t.start()
        return t

    def fresh():
        _rows.clear(); drawn.clear(); go.clear()
        while began.acquire(blocking=False):
            pass

    # 7 writes keep landing while a draw is under way
    first_only.clear()      # every draw is held until `go`
    fresh(); got = []
    ts = [reader(got)]; began.acquire(timeout=10)
    for _ in range(8):
        _rows.clear()
        ts.append(reader(got)); ts[-1].join(0.05)
    check("7 one draw under way however many writes and reads land during it", len(drawn) == 1, len(drawn))
    go.set()
    for t in ts:
        t.join(10)
    check("7 the reads after a write share the one queued draw", len(drawn) == 2 and sorted(g["n"] for g in got) == [1] + [2] * 8, (len(drawn), got))

    # 8 a draw that raises
    def raising_draw(viewer, page=1, closed_rows=True, cards=True):
        drawn.append(viewer); began.release(); go.wait(10)
        raise RuntimeError("draw failed")
    _rows._draw = raising_draw
    fresh(); got = []
    ts = [reader(got)]; began.acquire(timeout=10)
    ts += [reader(got) for _ in range(8)]
    ts[-1].join(0.3)
    go.set()
    for t in ts:
        t.join(10)
    check("8 a draw that raises: its waiting reads share the failure, none draws again", len(drawn) == 1 and got == ["draw failed"] * 9, (len(drawn), got))
    _rows._draw = held_draw

    # 9 a stuck draw with another queued behind it
    first_only.append(True); _rows.HUNG_SECONDS = 1.0
    fresh(); got = []
    stuck = reader([]); began.acquire(timeout=10)
    _rows.clear()
    ts = [reader(got) for _ in range(4)]
    for t in ts:
        t.join(5)
    check("9 the queued draw takes a stuck draw's place", stuck.is_alive() and len(drawn) == 2 and got == [{"v": _rows.VERSION, "n": 2}] * 4, (len(drawn), got))
    go.set(); stuck.join(10)

    # 10 the read that waits on the stuck draw is the one that gives it up, with a draw queued behind it
    fresh(); got = []
    stuck = reader([]); began.acquire(timeout=10)
    started = time.monotonic()
    waiter = reader(got); waiter.join(0.1)
    _rows.clear()
    left, late = _rows._left, []
    _rows._left = lambda key: left(key) + (0.5 if _th.current_thread() in late else 0)      # the queued read wakes after the waiting one, so the waiting one gives the stuck draw up
    queued = _th.Thread(target=lambda: read("", "en"), daemon=True); late.append(queued); queued.start()
    waiter.join(5); queued.join(5)
    took = time.monotonic() - started
    _rows._left = left
    check("10 a waiting read that gives the stuck draw up takes the queued one within one HUNG_SECONDS", stuck.is_alive() and got == [{"v": _rows.VERSION, "n": 2}] and took < 1.6, (round(took, 2), len(drawn), got))
    go.set(); stuck.join(10)
    _rows.HUNG_SECONDS = wait

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_home_rows_redraw():
    """A draw of the home rows after a write reuses what cannot have changed and nothing else (home_rows.read, md_inline, translate.commentary).

  1  the fleet's session names are read once a draw, not once a row, and again on the next draw
  2  an unchanged line is not parsed again, and its translation not checked again, on the next draw
  3  a write to one item redraws its row; the other rows are unchanged
  4  a translation stored after a draw shows on the next one
  5  each setting a kept line depends on (the board's own host, its canvas address, the mockup hosts) changes what the same text draws
  6  link labels are in the reader's language, whoever drew the line first, and follow an edit of the catalog file

    tests/run-suite home_rows      -> exit 0 / 1"""
    import json, os, re, sys, pathlib, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _env
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="home-rows-redraw-"); T = pathlib.Path(tmp)
    _env.write(tmp, _instance.apply(_instance.base_toml()), prefixes=True, person=True, rulebook=False)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    now = time.time()
    S1 = "00000000-0000-4000-8000-000000000001"
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({S1: {"name": "home-front", "machine": "a", "seen": now, "url": ""}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
    (T / "store/next-id").write_text("900")
    def item(i, line):
        meta = {"owner": S1, "mover": "Oliver", "needs": ["decision"], "ask": f"Decide: {line} \u00b7 Recommend: yes \u00b7 Stakes: low \u00b7 By: Fri", "next": f"gone-pane: looked at it\nOliver: {line}"}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"row {i}", "description": "A fixture item.", "status": "open", "updated": now - 60, "stateChanged": now - 60,
                                                        "confirmed": now - 60, "metadata": meta}))
    for i in (1, 2, 3): item(i, f"answer **question {i}**")

    ran, fails = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)

    from stackshot.core import config as _cfg, instance as _inst
    from stackshot.model import actor_names
    from stackshot.service import translate
    from stackshot.web import home_rows as _rows, i18n as _i18n
    from stackshot.web.ui import render_text as RT

    reads = []
    real_names = actor_names._fleet_names_read
    actor_names._fleet_names_read = lambda: (reads.append(1), real_names())[1]
    parsed = []
    md = RT._md()
    real_inline = md.renderInline
    md.renderInline = lambda text, *a: (parsed.append(text), real_inline(text, *a))[1]

    def draw(lang="en"):
        _rows.clear(); reads.clear(); parsed.clear()
        with _i18n.use(lang):
            d = _rows.read("")
        return {re.search(r'id="task-([^"]+)"', h).group(1): h for h in d["lists"]["your-move"]}

    first = draw()
    check("0 the three rows are drawn, and drawing them parses their lines", sorted(first) == ["a-1", "a-2", "a-3"] and any("question 1" in t for t in parsed), (sorted(first), parsed))
    check("1 the session names are read once a draw", len(reads) == 1, len(reads))

    second = draw()
    check("1 and again on the next draw: nothing is kept across draws", len(reads) == 1, len(reads))
    check("2 an unchanged line is not parsed again", parsed == [] and second == first, parsed)

    item(2, "answer **another question**")
    third = draw()
    check("3 the written item's row shows the new words", "<strong>another question</strong>" in third["a-2"] and "question 2" not in third["a-2"], third["a-2"])
    check("3 the other rows are as they were", (third["a-1"], third["a-3"]) == (first["a-1"], first["a-3"]))
    check("3 only the new words were parsed", parsed and all("another question" in t for t in parsed), parsed)

    before = draw("ko")
    seen = translate.commentary.cache_info() if hasattr(translate.commentary, "cache_info") else None
    KO = chr(0xC9C8) + chr(0xBB38)      # "question" in Korean, by code point: no file of the repository holds a Hangul letter
    src = "answer **question 1**"
    d = translate.cache_dir(); d.mkdir(parents=True, exist_ok=True)
    (d / "a1.json").write_text(json.dumps({"strings": {translate.key(src): f"**{KO} 1**"}, "tries": {}, "parked": {}}), encoding="utf-8")
    after = draw("ko")
    check("4 a translation stored after a draw shows on the next one", f"<strong>{KO} 1</strong>" in after["a-1"] and KO not in before["a-1"], after["a-1"])
    once = translate.commentary.cache_info() if seen is not None else None
    draw("ko")
    check("2 a translation already checked is not checked again", once is not None and translate.commentary.cache_info().misses == once.misses and translate.commentary.cache_info().hits > once.hits,
          (once, seen))

    text = "see https://board.example.test/guide and https://shots.example.test/mockup/7 and https://board.example.test/canvas/3"
    plain = RT.md_inline(text)
    check("5 by default every link is another site's", plain.count('target="_blank"') == 3 and ">mockup</a>" not in plain and "> mockup" not in plain and "mockup" not in re.sub(r'href="[^"]*"', "", plain), plain)
    _cfg.CFG.setdefault("instance", {})["board_url"] = "https://board.example.test"
    own = RT.md_inline(text)
    check("5 the board's own host: its links open in the same tab", own.count('target="_blank"') == 1, own)
    _cfg.CFG.setdefault("client", {})["mockup_hosts"] = ["shots.example.test"]
    mock = RT.md_inline(text)
    check("5 a mockup host: its page is labelled a mockup", re.sub(r'href="[^"]*"', "", mock).count("mockup") == 1, mock)
    _inst.BOARD_URL = "https://board.example.test"
    canvas = RT.md_inline(text)
    check("5 the board's canvas address: its page is labelled a mockup too", re.sub(r'href="[^"]*"', "", canvas).count("mockup") == 2, canvas)

    loc = T / "locale"; loc.mkdir()
    def catalog(mark):
        (loc / "ko.json").write_text(json.dumps({"link.releases": mark + " {repo}", "link.google_doc": mark + " doc"}), encoding="utf-8")
    catalog("second")
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(loc)
    def drawn(line, lang):
        with _i18n.use(lang):
            return RT.md_inline(line), real_inline(line)      # the kept line, and a fresh parse of the same text
    for order in (("en", "ko"), ("ko", "en")):
        line = f"{order[0]} first: https://github.com/acme/widgets/releases and [a label](https://example.test/a) and https://docs.google.com/document/d/1"
        got = [drawn(line, lang) for lang in order]
        check(f"6 a line drawn in {order[0]} then {order[1]} reads in each reader's language", all(kept == fresh for kept, fresh in got) and got[0][0] != got[1][0], got)
    catalog("edited words")
    kept, fresh = drawn(line, "ko")
    check("6 an edited catalog file changes what a kept line says", kept == fresh and "edited words widgets" in kept, (kept, fresh))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_home_rows_newest():
    """A draw slower than a reader can wait (stackshot/web/home_rows.py `read`).

  1  writes keep landing and each draw is slow: every read returns the newest finished rows within the limit, marked with their draw time, and they advance from draw to draw
  2  a write with a draw inside the limit shows on the next read, unmarked
  3  after clear() no rows from before it are returned: the read waits for its draw, and a draw begun before clear() is never the fallback
  4  a key read lately is redrawn after a write with no reader asking
  5  the all-boards page takes marked rows as a late board's, with their time
  6  a POST from a page and an answer from the app are a person's writes: no rows from before either are returned"""
    import json, pathlib, threading, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _env
    tmp = _scratch.mkdtemp(prefix="home-rows-newest-"); T = pathlib.Path(tmp)
    _env.write(tmp, _instance.set_person(_instance.apply(_instance.base_toml()), "ada"), require_marks=False, rulebook=False)
    for d in ("store/a", "fleet/a", "state", "brain", "touch"):
        (T / d).mkdir(parents=True, exist_ok=True)
    (T / "store/projects.json").write_text('{"pages": {}}')
    sys.path.insert(0, STACK)

    from stackshot.web import server, home_rows as R, all_boards, all_boards_view, board_home      # server wires the hooks
    from stackshot.core import store
    _env.no_publish(); _env.no_push(); _env.notices()

    ran, fails = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)

    drawn, slow = [], [0.0]
    def fake_draw(viewer, page=1, closed_rows=True, cards=True):
        drawn.append(viewer); n = len(drawn)
        time.sleep(slow[0])
        return {"v": R.VERSION, "n": n}
    R._draw = fake_draw
    R.WAIT_SECONDS, R.REDRAW_AFTER, asked = 0.3, 0.2, getattr(R, "ASKED_SECONDS", 0)
    R.ASKED_SECONDS = 0      # no redraw but check 4's

    def settle():
        end = time.monotonic() + 10
        while R._draws and time.monotonic() < end:
            time.sleep(0.01)

    def write():
        store._write_item(T / "w.json", {})
        board_home._board_home_drop()

    def timed():
        t0 = time.monotonic()
        d = R.read("")
        return round(time.monotonic() - t0, 2), d["n"], d.get("drawn")

    def fresh():
        slow[0] = 0.0; settle(); R.clear(); drawn.clear()

    # 1
    fresh(); R.read("")
    slow[0] = 1.0
    stop = threading.Event()
    def writing():
        while not stop.wait(0.05):
            write()
    w = threading.Thread(target=writing, daemon=True); w.start()
    time.sleep(0.1)
    seen = []
    for _ in range(10):
        seen.append(timed()); time.sleep(0.2)
    stop.set(); w.join(5)
    check("1 every read returns within the limit", max(x[0] for x in seen) < 0.8, seen)
    check("1 the rows advance from draw to draw", [x[1] for x in seen] == sorted(x[1] for x in seen) and len({x[1] for x in seen}) >= 3, seen)
    check("1 old rows are marked with their draw time", all(x[2] and time.time() - 60 < x[2] <= time.time() for x in seen), seen)

    # 2
    fresh(); a = R.read(""); write(); b = R.read("")
    check("2 a write with a fast draw shows on the next read, unmarked", b["n"] == a["n"] + 1 and "drawn" not in b, (a, b))

    # 3
    fresh(); R.read(""); slow[0] = 1.0; R.clear()
    got = timed()
    check("3 after clear() the read waits for its draw", got[0] >= 0.9 and got[1] == 2 and got[2] is None, got)
    fresh(); R.read(""); slow[0] = 1.0; write()
    before = threading.Thread(target=R.read, args=("",), daemon=True); before.start(); time.sleep(0.1)
    R.clear()
    got = timed()
    check("3 rows of a draw begun before clear() are not returned after it", got[1] == 3 and got[2] is None, (got, drawn))
    write()
    got = timed()
    check("3 and the draw begun since is the fallback", got[0] < 0.8 and got[1] == 3 and got[2], (got, drawn))
    before.join(10)

    # 4
    fresh(); R.ASKED_SECONDS = asked; getattr(R, "_asked", {}).clear()
    R.read(""); settle(); write()
    end = time.monotonic() + 5
    while len(drawn) < 2 and time.monotonic() < end:
        time.sleep(0.05)
    settle(); time.sleep(1.2)
    check("4 a key read lately is redrawn after a write, once", len(drawn) == 2, drawn)
    check("4 and the next read takes those rows", R.read("")["n"] == 2 and len(drawn) == 2, drawn)
    R.ASKED_SECONDS = 0

    # 5
    then = time.time() - 600
    got = all_boards._with_last("ada@example.com", "ada", all_boards.Read("b", "Board B", all_boards.OK, {"drawn": then, "counts": {}, "new": 0}), 1, "en", (True, True), 1, "", None)
    said = all_boards_view.notice([got], lambda at: f"<{int(at)}>")
    check("5 the page calls such a board late, with the rows' time", got.at == then and not got.quiet and f"&lt;{int(then)}&gt;" in said, (got, said))

    # 6
    from starlette.testclient import TestClient
    from stackshot.web import client_answer
    from stackshot.service import store as svcstore
    (T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "one", "description": "- a thing", "status": "open", "updated": time.time(),
        "metadata": {"owner": "team-back", "mover": "ada", "needs": ["decision"], "ask": "Decide: ship it? · Recommend: yes · Stakes: low · By: Fri"}}))
    client_answer.refusal = lambda machine: None
    client = TestClient(server.mcp.http_app())
    def app_answer():
        status, out = client_answer.post("m", {"key": "a1", "choice": "", "text": "a word back", "ref": client_answer._answers._question_ref(svcstore._load("a1"))})
        check("6 the app's answer is recorded", status == 200, (status, out))
    for what, post in (("a POST from a page", lambda: client.post("/for-you/seen", data={"id": "all"})), ("an answer from the app", app_answer)):
        fresh(); R.read(""); slow[0] = 1.0; post()
        got = timed()
        check(f"6 {what}: the next read waits for its draw, no rows from before", got[0] >= 0.9 and got[2] is None, got)

    settle()
    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "home_rows", [("home_rows_newest", part_home_rows_newest, []), ("home_groups", part_home_groups, []), ("home_look_rules", part_home_look_rules, []), ("home_rows_lang", part_home_rows_lang, []), ("home_rows_redraw", part_home_rows_redraw, [])])
