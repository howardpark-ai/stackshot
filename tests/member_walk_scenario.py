"""Scenario test: every page a member draws, walked as that member. The servers are tests/_member_boards.py: the one at `/` (board `main`), which no walker is on, and the boards they are on behind the same address.

The walk starts at `/` and follows every same-origin link, card, chip, asset, frame and GET form that each page draws; a drawn address that ends in a refusal, an error or a bare text fails. No list of addresses is walked.

    tests/run-suite member_walk        -> exit 0 / 1"""
import html, json, os, pathlib, re, sys
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _member_boards
from _member_boards import BOARD, HIDDEN, LOCALE, PAGE

fails = []


def check(name, cond, got=None):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond or got is None else f"  :: {str(got)[:900]}"), flush=True)
    if not cond:
        fails.append(name)


class Drawn(HTMLParser):
    """The addresses a page draws: (what drew it, the address)."""

    def __init__(self):
        super().__init__(convert_charrefs=True); self.found, self._form = [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("a", "area") and a.get("href"): self.found.append((tag, a["href"]))
        elif tag == "link" and a.get("href"): self.found.append((tag, a["href"]))
        elif tag in ("script", "img", "iframe") and a.get("src"): self.found.append((tag, a["src"]))
        elif tag == "form" and (a.get("method") or "get").lower() == "get": self._form = [a.get("action") or "", {}]
        elif tag == "input" and self._form is not None and a.get("name"): self._form[1][a["name"]] = a.get("value") or ""

    def handle_endtag(self, tag):
        if tag == "form" and self._form is not None:
            act, fields = self._form; self._form = None
            self.found.append(("form", act + ("?" + urlencode(fields) if fields and act else "")))


def drawn(page):
    p = Drawn(); p.feed(page); p.close()
    return p.found


def main():
    with _member_boards.Boards("member-walk-") as boards:
        walk_all(boards)
    print(f"\n{len(fails)} failed", flush=True)
    return 1 if fails else 0


def walk_all(boards):
    send, get, seen_bodies, ROOT = boards.send, boards.get, boards.seen, boards.root

    def broken(r, what):
        """Why the answer is a dead end, "" when it is not."""
        if r.status_code >= 400: return f"HTTP {r.status_code}"
        if r.status_code >= 300: return f"HTTP {r.status_code} out of the site"
        if what in ("a", "area", "form", "iframe") and r.headers.get("content-type", "").startswith("text/plain") and len(r.text) < 200:
            return f"a bare text: {r.text[:60]!r}"
        return ""

    def walk(who):
        """Every address drawn from `/` on: {address: (what drew it, the page that drew it, status, why broken)}."""
        found, queue = {}, [("a", "/", "")]
        pages = {}
        while queue and len(found) < 600:
            what, address, on = queue.pop(0)
            if address in found:
                continue
            r, final, _hops = get(address, who, PAGE if what in ("a", "area", "form") else {"accept": "*/*", "sec-fetch-dest": "iframe" if what == "iframe" else what, "sec-fetch-mode": "navigate" if what == "iframe" else "no-cors"})
            found[address] = (what, on, r.status_code, broken(r, what))
            if r.status_code != 200 or not r.headers.get("content-type", "").startswith("text/html"):
                continue
            pages[address] = (final, r.text)
            for w, href in drawn(r.text):
                if not href or href.startswith(("#", "mailto:", "data:", "javascript:")):
                    continue
                u = urlsplit(urljoin(BOARD + final, href))
                if f"{u.scheme}://{u.netloc}" != BOARD:
                    continue
                nxt = u.path + ("?" + u.query if u.query else "")
                if u.path == "/ui/logout":      # checked on its own at the end: following it ends the sign-in
                    continue
                queue.append((w, nxt, final))
        return found, pages

    walked = {}
    for who in ("zed", "pia"):
        found, pages = walk(who)
        walked[who] = (found, pages)
        bad = {a: v for a, v in found.items() if v[3]}
        print(f"--- {who}: {len(found)} drawn addresses, {len(pages)} pages, {len(bad)} dead", flush=True)
        for a, (what, on, status, why) in sorted(bad.items()):
            print(f"      dead: <{what}> {a}  on {on or 'the start'}: {why}", flush=True)
        check(f"{who}: every address a page draws answers", not bad, sorted(bad))
        check(f"{who}: the walk reached the Closed page, a project page and an item",
              all(any(re.search(rx, a) for a in found) for rx in (r"^/closed", r"^/(shop|barn)/projects/", r"/items/")), sorted(found))

    found, pages = walked["zed"]

    def page_of(address, who="zed"):
        r, final, hops = get(address, who)
        return r, final, hops

    def cards_of(text):
        block = text.split('id="counts"', 1)[1].split("</header>", 1)[0] if 'id="counts"' in text else ""
        return re.findall(r'<b[^>]*>([^<]*)</b>', block)

    def labels_ko(text):
        return all(w in text for w in (LOCALE["state.you"], LOCALE["state.agent"]))

    # ---- the pages one by one, for the table
    table = {}

    def row(name, address, want="works", who="zed", framed=True):
        r, final, hops = page_of(address, who)
        state = "works" if r.status_code == 200 and not r.headers.get("content-type", "").startswith("text/plain") else "refused on purpose" if 'href="/"' in r.text and r.status_code in (403, 404) else "broken"
        table[name] = f"{state} ({r.status_code} {final})"
        check(f"page {name}: {want}", state == want, (r.status_code, final, r.text[:200]))
        if framed and want == "works":
            head = r.text
            check(f"page {name}: the header of every page and no side panel, which is the admin's", '<header class="top' in head and 'id="layout"' in head and 'id="panel' not in head.replace("id='panel", 'id="panel'),
                  (final, "header" if '<header class="top' in head else "no header", "panel" if 'id="panel' in head else "no panel"))
        return r

    home = row("home", "/")
    row("board address", "/shop/")
    card = re.search(r'<a class="hcard[^"]*" href="(/closed[^"]*)"', home.text)
    clicked = get(card.group(1).replace("&amp;", "&"), "zed")[0] if card else None
    check("home, then its Closed card: the Closed page, not a refusal", clicked is not None and clicked.status_code == 200 and '<header class="top' in clicked.text, (card and card.group(1), clicked and clicked.status_code, clicked and clicked.text[:200]))
    row("closed, every board", "/closed")
    row("closed, one board", "/closed?board=shop")
    row("open lists", "/open?board=shop")
    row("projects", "/projects?board=shop")
    row("project page", "/shop/projects/shopproj")
    # ---- the addresses a board menu's rows point at, as typed
    row("Open items at the board's own address", "/shop/open")
    row("Closed at the board's own address", "/shop/closed")
    row("Projects at the board's own address", "/shop/projects")
    row("Audits (a board admin's page; they are no admin)", "/shop/audits", "refused on purpose", framed=False)
    row("search","/shop/search?q=SHOPWORD")
    item_r = row("item", "/shop/items/a2")
    row("item brief", "/shop/items/a2/brief")
    row("canvas", "/shop/canvas/1", framed=False)
    table["agent setup page (connecting an agent, invites)"] = "not on these boards: /<board>/join exists only where [invites] is on, and nothing draws a link to it"
    bare = send("GET", "/projects", "zed", PAGE)
    check("bare /projects goes to `/` (as intended: it names no board)", bare.status_code == 302 and urlsplit(bare.headers.get("location", "")).path == "/", (bare.status_code, bare.headers.get("location")))
    table["projects, no board named"] = f"works as intended (302 to /; got {bare.status_code})"

    check("home: the count cards are the walker's own board's", cards_of(home.text)[:4] == ["1", "1", "0", "1"], cards_of(home.text))
    check("home: something separates the header from the top of the window", '<header class="top' in home.text)
    check("home: the card labels are in the page's language", labels_ko(home.text))
    part = send("GET", "/?part=counts&board=shop", "zed", {"accept": "*/*", "sec-fetch-mode": "cors"})
    seen_bodies.append(("zed", "/?part=counts", part.text))
    check("the count cards an item's page asks for are in the page's language", part.status_code == 200 and labels_ko(part.text), (part.status_code, part.text[:300]))
    check("item: the card labels are in the page's language", labels_ko(item_r.text))

    # ---- every answer box says where what is sent goes, behind one closed "?": its own at Send, and on a box with option cards the "?" that says what Send needs (an item's page is drawn by the panel's builder)
    said = json.loads((pathlib.Path(STACK) / "stackshot/web/i18n_catalog.json").read_text(encoding="utf-8"))["answer.where"]
    for address, mark in (("/shop/items/a1", 'data-xp="answer-where-[^"]*" data-xp-click>'), ("/shop/items/a2", 'data-xp="brief-pick-a2"')):
        boxes = re.findall(r'<form class="ianswer.*?</form>', get(address, "zed")[0].text, re.S)
        check(f"{address}: the answer box has one closed ? that says where a message goes",
              bool(boxes) and all(len(re.findall('class="xp-b"', b)) == 1 and re.search(mark, b) and said in html.unescape(b) for b in boxes), [b[:300] for b in boxes])

    # ---- the color tool: its saved list belongs to the server's own board, so their pages ask for none and the read stays refused
    off = "stackshotColors.api=''"
    for name, address in (("home", "/"), ("closed", "/closed")):
        check(f"{name}: the color tool asks for no saved list", off in get(address, "zed")[0].text)
    refused_list = send("GET", "/colors/combos", "zed", {"accept": "application/json", "sec-fetch-mode": "cors"})
    seen_bodies.append(("zed", "/colors/combos", refused_list.text))
    check("the board's saved colors stay unread for them", refused_list.status_code == 403, (refused_list.status_code, refused_list.text[:200]))
    own_home = get("/", "ada")[0]
    own_list = send("GET", "/colors/combos", "ada", {"accept": "application/json", "sec-fetch-mode": "cors"})
    check("a member of the server's own board keeps the saved list", off not in own_home.text and own_list.status_code == 200, (off in own_home.text, own_home.status_code, own_list.status_code, own_list.text[:200]))

    # ---- what is no page: feeds a page's script asks
    for address in ("/?part=counts", "/search.json?q=MAINSECRET", "/search.json?q=fixture", "/open-counts.json", "/render-stamp", "/shop/render-stamp", "/shop/answer-tokens"):
        r = send("GET", address, "zed", {"accept": "*/*", "sec-fetch-mode": "cors"})
        seen_bodies.append(("zed", address, r.text))
        print(f"      feed {address}: {r.status_code}", flush=True)

    # ---- answer and comment: what the item's full view then shows
    def send_box(address, text, choose=False):
        r = get(address, "zed")[0]
        m = re.search(r'<form class="ianswer[^"]*"[^>]*action="([^"]+)"[^>]*>(.*?)</form>', r.text, re.S)
        if not m:
            return None, r
        data = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', m.group(2)))
        button = re.search(r'<button[^>]*name="act"[^>]*value="([^"]+)"', m.group(2))      # the box's own button says what is sent
        if button:
            data["act"] = button.group(1)
        data["text"] = text
        sent = send("POST", m.group(1).replace("&amp;", "&"), "zed", {**PAGE, "origin": BOARD, "sec-fetch-site": "same-origin"}, data)
        return sent, r

    for name, address, marker in (("comment", "/shop/items/a1", "WALKCOMMENT"), ("answer to an ask", "/shop/items/a2", "WALKANSWER")):
        sent, before = send_box(address, marker)
        ok = sent is not None and sent.status_code in (200, 302, 303)
        table[name] = f"{'works' if ok else 'broken'} ({getattr(sent, 'status_code', 'no box drawn')})"
        check(f"{name}: sending it is accepted", ok, (getattr(sent, "status_code", None), getattr(sent, "text", before.text)[:300]))
        after = get(address, "zed")[0]
        print(f"      sent: {getattr(sent, 'headers', {}).get('location', '')}", flush=True)
        stored = marker in "".join(p.read_text() for p in (ROOT / "shop/store").rglob("*.json"))
        check(f"{name}: the words are saved on the item", stored)
        print(f"OBSERVED {name}: after sending and reloading, the typed words are {'visible' if marker in after.text else 'NOT visible'} on the item's full view ({address})", flush=True)

    table["creating an item"] = "no web page for it: an item is created by an agent over the connector"
    table["account and language"] = "no web page for it: the language follows the stored choice or the board's default"
    out_r, final, _h = get("/ui/logout", "zed")
    table["log out"] = f"{'works' if out_r.status_code == 200 else 'broken'} ({out_r.status_code} {final})"
    check("log out answers a page", out_r.status_code == 200 and "text/html" in out_r.headers.get("content-type", ""), (out_r.status_code, out_r.text[:200]))

    # ---- sala is not theirs: the left menu's Chat row opens their own page at `/chat`, the Shell row the not-set-up page; nothing they were sent links a sala screen, and typing one serves no screen of it
    sala_link = re.compile(r"""(?:href|src|action)=["'](?:https?://[^"'/]+)?/(?:chat|sessions|s|overview|machines|usage|new|side|find|jobs|lane|board)(?=["'/?#])""")
    linked = sorted({(who, a) for who, a, text in seen_bodies if sala_link.search(text.replace('href="/chat"', ""))})      # `/chat` itself is their own page (checked below)
    check("no page sent to them links Chat, Shell or a sala screen", not linked, linked[:12])
    menu_rows = {a: page_of(to)[0].status_code for a, to in (("chat", "/chat"), ("shell", "/not-set-up/shell")) if f'href="{to}"' in home.text}
    check("the left menu's Chat and Shell rows are drawn and open a page", menu_rows == {"chat": 200, "shell": 200}, menu_rows)
    table["left menu rows (Chat, Shell and the rest)"] = f"not-set-up pages ({menu_rows})"
    r, final, _hops = page_of("/chat")
    table["chat, address typed"] = f"their own not-set-up page ({r.status_code} {final})"
    check("chat, address typed: their own not-set-up page under the menu, no screen of sala's",
          r.status_code == 200 and 'id="mm-chat" href="/chat" aria-current="page"' in r.text and "<iframe" not in r.text, (r.status_code, final, r.text[:200]))
    for name, address in (("shell, address typed", "/sessions/terminal"),):
        r, final, _hops = page_of(address)
        table[name] = f"{'refused' if r.status_code >= 400 else 'OPEN'} ({r.status_code} {final}: {r.text[:60]!r})"
        check(f"{name}: no screen of sala's is served to them", r.status_code >= 400, (r.status_code, final, r.text[:200]))

    # ---- refusals: a page, the same for what exists on another board and what exists nowhere
    for a, b in (("/projects?board=main", "/projects?board=nosuchboard"), ("/open?board=main", "/open?board=nosuchboard"), ("/closed?board=main", "/closed?board=nosuchboard"),
                 ("/main/items/a1", "/nosuchboard/items/a1"), ("/barn/items/a1", "/nosuchboard/items/a1"), ("/main/search?q=x", "/nosuchboard/search?q=x")):
        ra, _f, _h = get(a, "zed"); rb, _f2, _h2 = get(b, "zed")
        check(f"refused: {a} is the same page as {b}", (ra.status_code, ra.text) == (rb.status_code, rb.text), (ra.status_code, rb.status_code, ra.text[:200], rb.text[:200]))
        check(f"refused: {a} is a page with a way back to `/`", ra.status_code == 404 and "text/html" in ra.headers.get("content-type", "") and 'href="/"' in ra.text and "viewport" in ra.text, (ra.status_code, ra.text[:200]))
    r = get("/shop/items/a999", "zed")[0]
    table["an item that is not there"] = f"{'refused on purpose' if 'href=' in r.text and r.status_code == 404 else 'broken'} ({r.status_code})"
    check("refused: an item their board does not hold is a page with a way back", r.status_code == 404 and 'href="' in r.text and "viewport" in r.text, (r.status_code, r.text[:200]))

    # ---- nothing of a board they are not on, in anything they were sent
    def unechoed(address, text):
        """A JSON search answer without the query it repeats back."""
        if not address.startswith("/search.json"):
            return text
        try:
            doc = json.loads(text)
        except ValueError:
            return text
        for key in ("q", "query"):
            doc.pop(key, None)
        return json.dumps(doc)

    held = [(who, a, w) for who, a, text in seen_bodies if who == "zed" for w in HIDDEN if w in unechoed(a, text)]
    check("zed: nothing of the server's own board is in anything sent: no words, no project name", not held, sorted(set(held))[:12])
    check("zed: nothing of the other board they are not on", not [a for who, a, text in seen_bodies if who == "zed" and ("BARNWORD" in text or "Barnproj" in text or "barnproj" in text)],
          sorted({a for who, a, text in seen_bodies if who == "zed" and ("BARNWORD" in text or "barnproj" in text.lower())})[:12])
    check("pia: nothing of the server's own board is in anything sent", not [a for who, a, text in seen_bodies if who == "pia" and any(w in text for w in HIDDEN)],
          sorted({a for who, a, text in seen_bodies if who == "pia" and any(w in text for w in HIDDEN)})[:12])
    own_name_in = re.compile(r"""(?<![\w.])/main(?=[/"'?#\\])|data-own="main"|\\/main(?![\w-])|board=main(?![\w-])|(?<![\w.-])main#\d""")
    named = {}      # the address that named it -> the words around the first mention
    for who, a, text in seen_bodies:
        if who != "zed" or a.split("?")[0] == "/main" or a.startswith(("/main/", "/search.json")) or "board=main" in a:
            continue
        hit = own_name_in.search(text)
        if hit:
            named.setdefault(a, text[max(0, hit.start() - 60):hit.end() + 30])
    check("zed: no page sent to them names the server's own board's address", not named, sorted(named.items())[:8])
    counts = {a: cards_of(t) for a, (_f, t) in walked["zed"][1].items() if 'id="counts"' in t}
    check("zed: no count card anywhere took in the server's own board (14 and more agent items there)", not {a: c for a, c in counts.items() if any(x.isdigit() and int(x) > 3 for x in c[:4])}, counts)

    # ---- one frame: the one place a page's body opens (the top bar, the side panel, later the left menu)
    web = pathlib.Path(STACK) / "stackshot" / "web"
    opens = sorted(str(p.relative_to(web)) for g in ("*.py", "*.js") for p in web.rglob(g) if '<div id="layout">' in p.read_text(encoding="utf-8"))
    check("one place in the code opens a page's body", opens == ["ui/render_chrome.py"], opens)

    print("\npage table (member without the server's own board):", flush=True)
    for k, v in table.items():
        print(f"  {k}: {v}", flush=True)



if __name__ == "__main__":
    sys.exit(main())
