"""Scenario test: the list of a board's canvases at `/canvas` (web/routes/canvas.py `canvas_list`, ui/render_panel.py `canvases_html`). The servers are tests/_member_boards.py: the one at `/` (board `main`, run by
ada) and the boards `shop` and `barn` behind the same address, each with one canvas on its first item; zed is on `shop`, pia on `shop` and `barn`, neither on `main`.

  - one row a canvas with a current page, the one updated last first, with its number, title, time and item; a record that cannot be read, and one with no page yet, have no row;
  - a board with none says so;
  - the access rule is one canvas's: a person not on the board, and anyone not signed in, get from `/canvas` what `/canvas/<n>` gives them, and no title of another board's canvas ever appears.

    tests/run-suite canvas_list        -> exit 0 / 1"""
import datetime, html, json, os, pathlib, re, shutil, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _member_boards
from _member_boards import BOARD, PAGE

fails = []
TITLES = ("main canvas", "shop canvas", "barn canvas", "older canvas", "newer canvas")


def check(name, cond, got=None):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond or got is None else f"  :: {str(got)[:900]}"), flush=True)
    if not cond:
        fails.append(name)


def rows_of(text):
    """(address, number line, title, time, item line) of each row of the list, top to bottom."""
    out = []
    for li in re.findall(r'<li class="irow cvrow">(.*?)</li>', text, re.S):
        link = re.search(r'<a class="ir-link" href="([^"]*)"><span class="ir-id">(.*?)</span> <span class="hgoal">(.*?)</span></a>', li, re.S)
        age = re.search(r'<span class="ir-age">(.*?)</span>', li)
        who = re.search(r'<div class="ir-who">(.*?)</div>', li, re.S)
        out.append((*(html.unescape(v) for v in (link.groups() if link else ("", "", ""))), html.unescape(age.group(1)) if age else "", html.unescape(who.group(1)) if who else ""))
    return out


def titles_in(text):
    return {t for t in TITLES if t in text}


def order_and_content(boards):
    from stackshot.core import config as _cfg
    from stackshot.service import canvas as _canvas, canvas_write
    root = _canvas.root()
    stamp = lambda *a: datetime.datetime(2026, 3, *a, tzinfo=_cfg.tz()).timestamp()

    def at(number, modified):
        path = root / str(number) / "canvas.json"
        rec = json.loads(path.read_text(encoding="utf-8"))
        rec["current"]["modified"] = modified
        path.write_text(json.dumps(rec), encoding="utf-8")

    for title, item in (("older canvas", 1), ("newer canvas", 2)):
        canvas_write.add(f'<!doctype html><html><head><title>c</title></head><body><a href="{BOARD}/main/items/a{item}">a{item}</a><p>page</p></body></html>', title=title, session="main-build")
    at(1, stamp(5, 9, 30)); at(2, stamp(2, 20, 0)); at(3, stamp(9, 8, 5))
    for number, text in ((8, "not json"), (9, None)):      # an unreadable record, and a canvas with no page yet
        (root / str(number)).mkdir()
        rec = json.loads((root / "1/canvas.json").read_text(encoding="utf-8"))
        (root / str(number) / "canvas.json").write_text(text or json.dumps({**rec, "number": number, "title": "newer canvas", "current": None, "versions": []}), encoding="utf-8")

    r = boards.get("/canvas?board=main", "ada")[0]
    got = rows_of(r.text)
    check("the list answers, unreadable and pageless records and all", r.status_code == 200, (r.status_code, r.text[:300]))
    check("one row a canvas with a page, the one updated last first", [g[0].rsplit("/", 1)[-1] for g in got] == ["3", "1", "2"], got)
    check("a row opens `<board>/canvas/<n>`, and names number and title",
          [g[:3] for g in got] == [("/main/canvas/3", "Canvas 3", "newer canvas"), ("/main/canvas/1", "Canvas 1", "main canvas"), ("/main/canvas/2", "Canvas 2", "older canvas")], got)
    from stackshot.web.ui.render_text import when_words
    now = datetime.datetime.now(_cfg.tz())
    said = [when_words(datetime.datetime.fromtimestamp(stamp(*a), _cfg.tz()), True, now) for a in ((9, 8, 5), (5, 9, 30), (2, 20, 0))]
    check("a row says when it was last updated, in the board's zone", [g[3] for g in got] == said and said[0].endswith("08:05"), ([g[3] for g in got], said))
    # canvas 1 is the fixture's: its link names an item the board does not hold, so its row has the id alone
    check("a row names the item it belongs to, with its subject", [g[4] for g in got] == ["a2 MAINSECRET decision", "a1 MAINSECRET agent job", "a1 MAINSECRET agent job"], [g[4] for g in got])
    check("the list is not kept by the browser and carries no canvas page policy", "no-store" in r.headers.get("cache-control", "") and "sandbox" not in r.headers.get("content-security-policy", ""), dict(r.headers))
    check("no other board's canvas is on it", not titles_in(r.text) & {"shop canvas", "barn canvas"}, titles_in(r.text))

    moved = boards.send("GET", "/main/canvas", "ada", PAGE)
    check("`/<board>/canvas` moves to the shell's address, as Projects does", (moved.status_code, moved.headers.get("location")) == (302, "/canvas?board=main"), (moved.status_code, moved.headers.get("location")))
    moved = boards.send("GET", "/canvas", "ada", PAGE)
    check("`/canvas` with no board named goes to `/`, as Projects does", (moved.status_code, moved.headers.get("location")) == (302, "/"), (moved.status_code, moved.headers.get("location")))
    r = boards.send("POST", "/canvas?board=main", "ada", PAGE)
    check("the list is read only", r.status_code in (403, 405), r.status_code)

    for number in (1, 2, 3, 8, 9):
        shutil.rmtree(root / str(number))
    r = boards.get("/canvas?board=main", "ada")[0]
    check("a board with no canvas says so", r.status_code == 200 and not rows_of(r.text) and '<p class="empty">No canvases yet.</p>' in r.text, (r.status_code, r.text[-600:]))


def access(boards):
    def answer(address, who):
        r = boards.send("GET", address, who, PAGE)
        return r.status_code, r.headers.get("location", ""), r.text

    # the same person, the same spelling of the address, the list against one canvas of that board (number 1 is every board's first)
    pairs = [("/canvas", "/canvas/1", "zed"), ("/canvas", "/canvas/1", "pia"), ("/main/canvas", "/main/canvas/1", "zed"), ("/canvas?board=main", "/canvas/1?board=main", "zed"),
             ("/canvas", "/canvas/1", None), ("/canvas?board=main", "/canvas/1?board=main", None), ("/main/canvas", "/main/canvas/1", None), ("/shop/canvas", "/shop/canvas/1", None),
             ("/barn/canvas", "/barn/canvas/1", "zed")]
    for listed, one, who in pairs:
        a, b = answer(listed, who), answer(one, who)
        # a sign-in comes back to the address asked, so `next` differs by what was asked: the rest of the answer is the same
        same = a[0] == b[0] and a[1].split("?next=")[0] == b[1].split("?next=")[0] and (not a[1] or a[1].startswith("/ui/login?next="))
        check(f"{who or 'signed out'} {listed}: what {one} gives them", same and a[0] != 200, (a[:2], b[:2]))
        check(f"{who or 'signed out'} {listed}: no canvas's title", not titles_in(a[2]), titles_in(a[2]))
    for who, address, own in (("zed", "/canvas?board=shop", "shop canvas"), ("zed", "/shop/canvas", "shop canvas"), ("pia", "/canvas?board=barn", "barn canvas")):
        r = boards.get(address, who)[0]
        check(f"{who} {address}: the list of their own board, and no other board's canvas", r.status_code == 200 and titles_in(r.text) == {own} and len(rows_of(r.text)) == 1, (r.status_code, titles_in(r.text), r.text[:300]))


def main():
    with _member_boards.Boards("canvas-list-") as boards:
        access(boards)
        order_and_content(boards)
    print(f"\n{len(fails)} failed", flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
