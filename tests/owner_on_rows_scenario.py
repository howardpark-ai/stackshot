"""Scenario test for the owner's name staying out of every card header (Board.project_line in ui/render_home.py; the line above a row's title, `.ir-proj`, in ui/kit.py; the brief's head in ui/brief.py) — fixture data, no live store, no network, no server.

A card header names the project alone. The owner (the item's contact, the session the item page's side column shows as Owner) is data, kept in that side column, and never drawn in a header.

Covers:
  * home (Your move, On agent, Waiting) and the Closed page (New, Last 14 days): the line above the title is the project's link alone, whatever the owner (a live pane, none, none stored); an item with no project has no line;
  * a project page: its rows, open and completed, draw no line at all (no owner and no project name), and still have the title with its id and the age;
  * the brief panel's head and the item's brief page: the project and the state tag above `#id title`;
  * the owner is still drawn in the item page's side column (Owner row), so the check above is not passing for want of an owner;
  * the stylesheet no longer carries the owner's link style.

    tests/run-suite owner_on_rows        -> exit 0 / 1"""
import datetime, json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="ownrows-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
toml = toml.replace('session_view = ""', 'session_view = "https://sala.example.org/#s={name}"', 1); assert "sala.example.org" in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
ZONE = datetime.timezone(datetime.timedelta(hours=4))
NOW = datetime.datetime(2026, 10, 27, 10, 0, tzinfo=ZONE)
now = NOW.timestamp(); H, D = 3600.0, 86400.0
FRONT, BACK = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
LIVE, GONE, OTHER = "team-front", "team-gone", "team-other"      # LIVE has a pane (the fleet lists it now), GONE is a name no pane carries, OTHER stands for a stored contact the resolver overrides
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({FRONT: {"name": LIVE, "machine": "a", "seen": now, "url": "https://example.invalid/front"},
                                                     BACK: {"name": "team-back", "machine": "a", "seen": now, "url": "https://example.invalid/back"}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": LIVE, "status": "active", "board": [], "board_open": 0,
                       "agents": {LIVE: "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}},
    "projects/alpha/sub-work": {"title": "Sub work", "name": "Sub work", "org": "home", "tags": [], "type": "project", "session": LIVE, "status": "active", "board": [], "board_open": 0}}}))
(T / "store/project-record.json").write_text(json.dumps({"projects": {f"prj_{0xcafe:08x}": {"name": "Alpha", "type": "project", "status": "active", "page": "projects/alpha"}}}))
(T / "brain/projects/alpha.md").write_text(f"---\ntitle: Alpha\ndisplay-name: {LIVE}\nagents:\n  {LIVE}: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
(T / "state").mkdir(exist_ok=True); (T / "state/waiting.json").write_text(json.dumps({"baseline": now - 100 * D, "seen": {}, "reported": []}))


def item(i, subject, status="open", age=3 * H, project="projects/alpha", **meta):
    meta = {"owner": BACK, "next": "team-back: do the thing", **meta}
    if project: meta["project"] = project
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "A fixture item.", "status": status, "updated": now - age, "state_updated": now - age,
                                                    "confirmed": now - age, "metadata": meta}))


# a decision on the owner (Your move), an item on an agent, a wait, each with an owner or without; two closed ones, one of them an agent's close the Closed page lists under New
item(1, "[home] a decision for the owner", needs=["decision"], ask="Decide: ship it? · Recommend: yes · Stakes: low · By: Fri", next="Oliver: answer the ask", contact=LIVE)          # owner with a live pane
item(2, "[home] an item on an agent", contact=GONE)                                                                                                                            # owner with no pane
item(3, "[home] an item with no owner")                                                                                                                                        # no contact
item(4, "[home] a wait", hold=True, wake=(NOW + datetime.timedelta(days=3)).strftime("%Y-%m-%d"), mover="team-back", contact=LIVE)                                      # Waiting
item(5, "[home] stored contact is not the owner", contact=OTHER)                                                                                                               # the resolver names LIVE
item(6, "[home] closed by an agent", status="completed", age=2 * H, outcome="done", reason="shipped", contact=LIVE)                                                              # New and Last 14 days
item(7, "[home] closed earlier", status="completed", age=3 * D, outcome="done", reason="shipped", contact=GONE)                                                                  # Last 14 days only
item(8, "[home] closed with no owner", status="completed", age=4 * D, outcome="done", reason="shipped")
item(9, "[home] no project, an owner", project="", contact=LIVE)                                                                                                                # no project: the owner alone, on home
item(10, "[home] filed on a sub-page", project="projects/alpha/sub-work", contact=LIVE)                                                                                          # a sub-page of Alpha, with an owner
item(11, "[home] closed, filed on a sub-page", project="projects/alpha/sub-work", status="completed", age=1 * H, outcome="done", reason="shipped", contact=GONE)                   # New and Last 14 days
logging.disable(logging.INFO)
from stackshot.service import landed
landed.record("a6", now - 2 * H, "done", by="team-back", project="projects/alpha", now=now)
landed.record("a11", now - 1 * H, "done", by="team-back", project="projects/alpha/sub-work", now=now)

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
from stackshot.web.ui import render, kit

def board(**kw): return render.Board(str(T / "store"), now=NOW, **kw)

LI = re.compile(r'<li class="irow[^"]*"[^>]*>(.*?)</li>', re.S)
def lines(page):
    """[(item number, the inner html of the row's project line or None)] for every row of the page, in document order."""
    out = []
    for b in LI.findall(page):
        m = re.search(r'href="/items/a?(\d+)"', b)
        pj = re.search(r'<div class="ir-proj">(.*?)</div>', b, re.S)
        out.append((int(m.group(1)), pj.group(1) if pj else None))
    return out
def of(page, n, which=0):
    got = [pj for i, pj in lines(page) if i == n]
    return got[which] if len(got) > which else "(no row)"
PROJECT = r'<a class="pjl" href="/projects/alpha">[^<]+</a>'
OWNERS = (LIVE, GONE, OTHER)
def named(html): return [o for o in OWNERS if o in html]

home = board().html()
closed = board().landed_html()
proj = board().routing_html("projects/alpha")

# ---- home and Closed: the project alone, whatever the owner
check("home: every row with a project has the project's link alone above the title, for an owner with a live pane, with none, and with no owner",
      all(re.fullmatch(PROJECT, of(home, n) or "") for n in (1, 2, 3, 4, 5, 10)), [of(home, n) for n in (1, 2, 3, 4, 5, 10)])
check("home: an item with no project has no line, though it has an owner", of(home, 9) is None, of(home, 9))
check("home: no row's line names an owner", not [(i, pj) for i, pj in lines(home) if pj and named(pj)] and len(lines(home)) >= 6 and 'class="pjo"' not in home, lines(home))
check("Closed, New and Last 14 days: the project alone above the title in every row (the item drawn twice too)",
      all(re.fullmatch(PROJECT, of(closed, n, k) or "") for n, k in ((6, 0), (6, 1), (7, 0), (8, 0), (11, 0), (11, 1))) and [i for i, _ in lines(closed)].count(6) == 2 and not named("".join(pj or "" for _i, pj in lines(closed))),
      [of(closed, n, k) for n, k in ((6, 0), (6, 1), (7, 0), (8, 0))])
check("a row filed on a sub-page names the top-level project, as before", ">home/Alpha</a>" in of(home, 10) and "Sub work" not in "".join(pj or "" for _i, pj in lines(home)), of(home, 10))

# ---- a project page: no line, and the row keeps its title, id and age
rows = {}
for b in LI.findall(proj): rows[int(re.search(r'href="/items/a?(\d+)"', b).group(1))] = b
check("project page: no row has a project line (no owner, no project name), open and completed alike", rows and all('class="ir-proj"' not in b for b in rows.values()) and set(rows) >= {1, 2, 3, 4, 6, 7}, sorted(rows))
check("project page: each row still has its title line with the id and the age, and no empty line above it",
      all('class="ir-top"' in b and 'class="ir-id"' in b and "ir-age" in b and 'class="ir-proj"></div>' not in b for b in rows.values()), next(iter(rows.values()))[:300])
check("project page: no owner's name in a row's header (everything before its title line)", not [i for i, b in rows.items() if named(b.split('class="ir-top"')[0])], None)

# ---- the brief panel's head and the item's brief page
from stackshot.web.ui import brief
art = {n: brief.article(board(), f"a{n}", None)[0] for n in (1, 2, 3, 4, 9)}
pg = {n: brief.page(board(), f"a{n}", None) for n in (1, 2, 3)}
def head_of(html): return re.search(r'<header class="bhead">(.*?)</header>', html, re.S).group(1)
STATE = r' <span class="tag t-[\w-]+">[^<]*</span>'      # the brief's head says the item's state beside the project
check("the brief panel's head: the project's link and the state tag above `#id title`, for an owner with a live pane, with none and with none stored",
      all(re.match(rf'<div class="ir-proj">{PROJECT}{STATE}</div><\w+[^>]* class="ir-top"', head_of(art[n])) and not named(head_of(art[n])) for n in (1, 2, 3, 4)), [head_of(art[n])[:300] for n in (1, 2, 3)])
check("the brief panel's head: an item with no project has the state tag alone: no project link and no owner",
      bool(re.match(r'<div class="ir-proj"><span class="tag t-[\w-]+">[^<]*</span></div>', head_of(art[9]))) and 'class="pjl"' not in head_of(art[9]) and not named(head_of(art[9])), head_of(art[9])[:300])
check("the item's brief page: the same head, no owner's name in it", all(re.match(rf'<div class="ir-proj">{PROJECT}{STATE}</div><h1 class="ir-top"', head_of(pg[n])) and not named(head_of(pg[n])) for n in (1, 2, 3)), head_of(pg[1])[:300])
check("no brief head draws an owner's link", 'class="pjo"' not in "".join(art.values()) + "".join(pg.values()), None)

# ---- the owner stays as data: the item page's side column
b = board()
side = {n: b.owner_row(b.item(f"a{n}"), None)[1] for n in (1, 2, 4)}
detail = b.item_html("a1")
check("the item page's side column still names the owner (Owner row): a link with a live pane, text without one, no row without an owner",
      LIVE in side[1] and "<a" in side[1] and GONE in side[2] and "<a" not in side[2] and LIVE in side[4] and f"<dd>{side[1]}</dd>" in detail and b.owner_row(b.item("a3"), None) == ("", ""),
      (side, b.owner_row(b.item("a3"), None)))
h1 = re.search(r'<h1[^>]*>(.*?)</h1>', detail, re.S)
check("…and the item page's own header (h1) does not carry it", h1 is not None and not named(h1.group(1)), h1 and h1.group(1)[:200])

# ---- the stylesheet and the row
css = kit.CSS
check("the stylesheet keeps the project line's style and no longer styles an owner link there", re.search(r"\.ir-proj\{[^}]*color:var\(--mut\)", css) and ".ir-proj a.pjl{color:var(--mut)}" in css and "pjo" not in css, None)
check("kit.row draws whatever project_html it is given in the one line, and none when empty",
      kit.row(href="/items/1", rid="item-1", title="t", project_html='<a class="pjl" href="#">x</a>').count('class="ir-proj"') == 1 and 'ir-proj' not in kit.row(href="/items/1", rid="item-1", title="t"))

print(f"ok: owner kept out of card headers scenario, {len(ran)} checks" if not fails else f"FAILED: owner kept out of card headers scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1 if fails else 0)
