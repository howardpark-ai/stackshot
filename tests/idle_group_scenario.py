"""Scenario test for the "Nobody on it" group (web/home.py `split_idle`): an open item on an agent whose row reads "idle over 1 h", with no step status running, is listed apart from the agents' list on every
surface that lists by state -- made-up data, a temp folder, no server, no network.

    tests/run-suite idle_group -> exit 0 / 1"""
import json, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="idle-group-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.set_person(_instance.apply(_instance.base_toml()), "member-a"))
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
now = time.time(); H = 3600
(T / "secrets/identity").write_text("[masked secret]" + "s" * 32)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))


def item(i, subject, age_s=None, **meta):
    if age_s is not None:
        meta["last_activity"] = {"at": now - age_s, "kind": "update", "what": "looked at it"}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - 5 * H, "state_updated": now - 5 * H,
        "confirmed": now - 5 * H, "metadata": {"project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it", **meta}}))


def helper(age_s):
    return [{"id": "w", "text": "building it", "agent": "alpha-build", "state": "in progress", "ts": now - age_s}]


item(1, "worked ten minutes ago", 600)
item(2, "silent for two hours", 2 * H)
item(3, "silent record, a helper running", 2 * H, work=helper(20 * 60))
item(4, "silent, release queued", 2 * H)
item(5, "no activity record")
item(6, "silent, a status line left behind", 3 * H, work=helper(3 * H))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "status": "active"}}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

from stackshot.web import all_boards as _ab, all_boards_view as _view, home_rows as _rows, last_counts as _counts, render as _text
from stackshot.web.ui import render as _ui

_env.no_publish()
_ui.Board.queued_release_ids = lambda self: {"a4"}
STORE = str(T / "store")
fails = []


def check(name, cond, got=None):
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


def ids(pairs):
    return sorted(r["gid"] for r, _m in pairs)


def section(html, sid):
    m = re.search(rf'<section id="{sid}".*?</section>', html, re.S)
    return m.group(0) if m else ""


def shown(html):
    return sorted(set(re.findall(r'href="[^"]*/items/(a\d+)"', html)) or set("a" + n for n in re.findall(r'class="ir-id">[^<]*?#?(\d+)<', html)))


board = _ui.Board(STORE)
lists = board.home_lists()
check("home: the working list holds the fresh item, the one with a running helper and the one with no record", ids(lists["agents"]) == ["a1", "a3", "a5"], ids(lists["agents"]))
check("home: the silent items are in their own list; a queued release stays Queued for release", ids(lists.get("idle", [])) == ["a2", "a6"] and ids(lists["release"]) == ["a4"], lists.keys())
html = board.html()
check("home: the section stands directly after On agent", 0 < html.find('<section id="agents-at-work"') < html.find('<section id="nobody-on-it"') < html.find('<section id="queued-release"'))
sec = section(html, "nobody-on-it")
check("home: headed Nobody on it with its count", '<h2>Nobody on it <span class="count">2</span></h2>' in sec, sec[:300])
check("home: its rows are the agents' card, pill and all", sec.count('data-st="agent"') == 2 and 'class="ir-pill"' in sec and shown(sec) == ["a2", "a6"], (shown(sec), sec[:600]))
check("home: the live update swaps it as a block of its own", re.search(r'<meta name="stackshot-blocks" content="[^"]*\bnobody-on-it=', html))
cards = re.findall(r'<a class="hcard[^"]*" href="([^"]*)"[^>]*><b>(\d+)</b>', html)
check("home: its own count card after On agent", [c for c in cards][1:3] == [("#agents-at-work", "3"), ("#nobody-on-it", "2")], cards)
feed = board.open_counts()
check("feed: counted separately, the total still every open item", (feed["active"], feed.get("idle"), feed["total"]) == (3, 2, 6), feed)
page = board.open_html("idle")
check("open page: its own tab, holding its rows", 'data-state="idle" aria-current="page"><span>Nobody on it</span><b>2</b>' in page and shown(section(page, "open-list")) == ["a2", "a6"], page[-200:])
project = board.project_items("projects/alpha")[2]
heads = re.findall(r'data-fold="project\.items\.(\w[\w-]*)"', project)
check("project page: its own list directly after On agent", heads[:3] == ["agents", "idle", "release"], heads)

_text.Board.queued_release_ids = lambda self: {"a4"}
for name, mod in (("html board", _ui), ("text board", _text)):
    b = mod.Board(STORE)
    counts = b.phase_counts()
    brief, md = b.brief().splitlines()[0], b.markdown()
    check(f"{name}: a queued release stays an agent's item, the silent ones are apart", (counts["agents"], counts.get("idle"), counts["open"]) == (4, 2, 6), counts)
    check(f"{name}: the brief's first line names it", "4 on agents, 2 nobody on it, 0 waiting" in brief, brief)
    working = md[md.find("\n## On agents\n"):md.find("\n## Nobody on it\n")]
    apart = md[md.find("\n## Nobody on it\n"):md.find("\n## Completed")]
    check(f"{name}: board.md lists it in its own section", "worked ten minutes ago" in working and "silent for two hours" not in working and "silent for two hours" in apart, (working[:300], apart[:300]))

answer = _rows.read("")
check("all boards: a board sends the list and its count", answer["counts"].get("idle") == 2 and len(answer["lists"].get("idle", [])) == 2 and _rows.valid(answer), answer["counts"])
read = _ab.Read("b1", "alpha", _ab.OK, answer)
body = _view.body([read], lambda n: True, lambda t: "now")
check("all boards: its own section after On agent", 0 < body.find('<section id="agents-at-work"') < body.find('<section id="nobody-on-it"') < body.find('<section id="queued-release"'))
check("all boards: the totals carry it", _ab.totals([read]).get("idle") == 2, _ab.totals([read]))
older = json.loads(json.dumps(answer)); older["counts"].pop("idle"); older["lists"].pop("idle")
old = _ab.Read("b2", "beta", _ab.OK, older)
check("all boards: a board of an older release is still read", _rows.valid(older) and "nobody-on-it" not in _view.body([old], lambda n: True, lambda t: "now"))
_counts.put("member-a", "b1", answer["counts"], 0)
check("all boards: the kept counts keep it", _counts.get("member-a", "b1")[1]["counts"].get("idle") == 2, _counts.get("member-a", "b1"))

_counts.put("member-a", "b3", answer["counts"], 0)
at, kept, _whole = _ab._last_known("member-a", ("member-a", "b3", 1, "en", (True, True)))
gone = _ab.Read("b3", "gamma", _ab.AWAY, kept, at)
try:
    drawn = _view.body([gone], lambda n: True, lambda t: "now")
except KeyError as e:
    drawn = f"KeyError {e}"
check("all boards: an unreachable board with only kept counts still draws them", 'id="nobody-on-it"' in drawn, drawn[:300])

# progress takes the item back; with nothing left the group, its card and its tab are gone
for i, subject in ((2, "silent for two hours"), (4, "silent, release queued"), (6, "silent, a status line left behind")):
    item(i, subject, 60)
board = _ui.Board(STORE)
lists, html = board.home_lists(), board.html()
check("progress: the items are working again", ids(lists["agents"]) == ["a1", "a2", "a3", "a5", "a6"], ids(lists["agents"]))
check("empty: no section, no card, no count", "nobody-on-it" not in html.split("</style>")[-1] and "Nobody on it" not in html and "idle" not in board.open_counts() and board.open_html("idle").count("Nobody on it") == 0)
check("empty: the brief and board.md do not name it", "nobody on it" not in (board.brief() + board.markdown()).lower())

print(f"{'FAIL' if fails else 'ok'}: idle group, {len(fails)} failed")
sys.exit(1 if fails else 0)
