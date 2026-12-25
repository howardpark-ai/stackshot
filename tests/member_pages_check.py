"""Browser check (run by .github/workflows/browser.yml, not in the suite loop): the pages of a member who is not on the board the server at `/` serves, as a person sees them. The servers are
tests/_member_boards.py; the browser's requests are handed to them with that member's session, as the proxy in front would hand them on. At 390 px (touch) and 1280 px it checks that:

  - home, then a tap on the Closed count card, opens the Closed page;
  - home, the Closed page and a refused page have the header, nothing on them sits against the top edge of the window, and none scrolls sideways;
  - a refused page has a link back to `/`;
  - there is no script error.

    tests/run-suite member_pages_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    MEMBER_PAGES_SHOTS=<folder> also saves a screenshot of each page there."""
import os, pathlib, sys
from urllib.parse import urlsplit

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


def handler(boards, who):
    def handle(route):
        req = route.request
        u = urlsplit(req.url)
        if f"{u.scheme}://{u.netloc}" != BOARD:
            return route.abort()
        if "live=1" in u.query.split("&"):      # the live stream never ends, and requests are answered here, on the browser's own thread: left open, never refused (a refusal puts up the connection notice, which pushes the page down)
            return None
        headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "cookie", "content-length", "accept-encoding")}
        r = boards.send(req.method, u.path + ("?" + u.query if u.query else ""), who, headers, content=req.post_data_buffer)
        route.fulfill(status=r.status_code, headers={k: v for k, v in r.headers.items() if k.lower() not in ("content-length", "content-encoding", "transfer-encoding", "connection")}, body=r.content)
    return handle


def main():
    from playwright.sync_api import sync_playwright
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True)
    with _member_boards.Boards("member-pages-") as boards, sync_playwright() as p:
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
        browser.close()
    print(f"\n{len(fails)} failed", flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
