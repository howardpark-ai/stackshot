"""Board-switcher menu check (a browser; run by .github/workflows/board-menu.yml, not in the suite loop). The rules and markup of the menu beside the board's name (web/routes/my_boards.py switcher,
the header.top .bmenu rules of web/ui/render.py) are pinned in tests/my_boards_scenario.py; this is what only a browser shows. The board's home page is written into a temporary folder
(no live store, no network) with the switcher on, once with the board's own name and once with a long one, and the browser opens the file. At 390 px (touch) and 1280 px, light and dark, it checks that:

  - every row is one line: the name is cut with an ellipsis when it is long, never wrapped, and the check mark is on the same line as the name;
  - every row is at least 44 px tall;
  - the menu lies whole inside the screen (left and right edges within the window, the page does not scroll sideways), long name or short;
  - every row has the same font family, size and weight, and the current row is not bold;
  - the menu has one row, the current board, and no heading row; that row has the check (one mark), and the menu shows no "current" word; its accessible label says it is the current board;
  - no state of a row is underlined (at rest, on hover, on keyboard focus); hover and focus change the row's background color;
  - the row's words contrast with the menu's ground (4.5 : 1) and the ground differs between light and dark;
  - the roles are kept (the menu, its items), and Escape closes the menu.

    tests/run-suite board_menu_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    BOARD_MENU_SHOTS=<folder> also saves a screenshot of each open menu there."""
import json, logging, os, pathlib, re, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="bmenuchk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("BOARD_MENU_SHOTS", "")
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, _n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert _n == 1
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects", "pages"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web.ui import render as r2
from stackshot.web.routes import my_boards as _mb

fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


_mb.enabled = lambda: True      # the switcher is drawn on a board with a members file; the check has none
home = r2.Board(str(T / "store")).html()
m = re.search(r'<span class="bmn">(.*?)</span>', home); assert m, "the page has no switcher"
LONG = "A board with a very long name that cannot fit inside a phone screen however it is set"
FILES = {"short": T / "pages" / "short.html", "long": T / "pages" / "long.html"}
FILES["short"].write_text(home, encoding="utf-8")
for _n, _h in (("projects", r2.Board(str(T / "store")).projects_html()), ("closed", r2.Board(str(T / "store")).landed_html())):      # other pages' headers: the buttons stay reachable there too
    FILES[_n] = T / "pages" / f"{_n}.html"; FILES[_n].write_text(_h, encoding="utf-8")
FILES["long"].write_text(home.replace(m.group(0), f'<span class="bmn">{LONG}</span>', 1).replace(f'aria-label="{m.group(1)}, ', f'aria-label="{LONG}, ', 1), encoding="utf-8")

# the open menu: its box, its rows (box, one line or not, font, decoration, check marks), and the page's width
MENU = r"""() => { const d = document.querySelector('details.bsw'), mn = d.querySelector('.bmenu'), r = mn.getBoundingClientRect(), s = getComputedStyle(mn);
  const lum = c => { const v = c.match(/[\d.]+/g).slice(0, 3).map(x => { x = x / 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const rows = [...mn.querySelectorAll('a, button')].map(a => { const c = getComputedStyle(a), n = a.querySelector('.bmn') || a, b = a.getBoundingClientRect(), nb = n.getBoundingClientRect(), k = a.querySelector('.bmc'),
    cl = lum(c.color), gl = lum(s.backgroundColor);
    return {text: a.innerText.trim(), cur: a.classList.contains('cur'), h: b.height, oneLine: (() => { const q = document.createRange(); q.selectNodeContents(n); return q.getBoundingClientRect().height < 1.6 * parseFloat(c.fontSize); })(), cut: n.scrollWidth > n.clientWidth + 1 && c.textOverflow !== 'clip' || n.scrollWidth <= n.clientWidth + 1,
    clipped: n.scrollWidth > n.clientWidth + 1, family: c.fontFamily, size: c.fontSize, weight: c.fontWeight, deco: c.textDecorationLine, bg: c.backgroundColor, color: c.color, role: a.getAttribute('role'), tag: a.tagName, href: a.getAttribute('href') || (a.form ? a.form.getAttribute('action') : null),
    label: a.getAttribute('aria-label'), markOnLine: k ? Math.abs((k.getBoundingClientRect().top + k.getBoundingClientRect().bottom) / 2 - (nb.top + nb.bottom) / 2) < 8 : null, mark: k ? k.textContent.trim() : null,
    contrast: (Math.max(cl, gl) + 0.05) / (Math.min(cl, gl) + 0.05)}; });
  return {open: d.open, role: mn.getAttribute('role'), left: r.left, right: r.right, top: r.top, bottom: r.bottom, vw: document.documentElement.clientWidth, sw: document.documentElement.scrollWidth, ground: s.backgroundColor,
    words: mn.innerText.toLowerCase(), marks: mn.querySelectorAll('.bmc').length, headings: mn.querySelectorAll('.bmh').length, rows}; }"""
ROW = "i => { const a = document.querySelectorAll('.bmenu a')[i], c = getComputedStyle(a); return {deco: c.textDecorationLine, bg: c.backgroundColor, shadow: c.boxShadow}; }"
grounds = {}

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    try: br = p.chromium.launch()
    except Exception as e:
        print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
    for scheme in ("light", "dark"):
        for width, phone in ((390, True), (700, False), (1280, False)):
            for name, path in FILES.items():
                tag = f"{name} name, {width} px, {scheme}"
                ctx = br.new_context(viewport={"width": width, "height": 760}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {})); pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e))); pg.goto(path.as_uri()); pg.wait_for_timeout(150)
                top = pg.evaluate("() => ['panel-open', 'theme'].map(i => { const b = document.getElementById(i), r = b.getBoundingClientRect(), e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return b.contains(e); })")
                check(f"{tag}: the summary-panel and theme buttons are on top of the header bar (a tap reaches them)", all(top), top)
                pg.click("summary.bsw-b", force=True); pg.wait_for_timeout(60); s = pg.evaluate(MENU); rows = s["rows"]
                check(f"{tag}: the menu opens, with its role and two rows, the current board and Sign out", s["open"] and s["role"] == "menu" and len(rows) == 2 and all(x["role"] == "menuitem" for x in rows), s)
                check(f"{tag}: the menu's last row is Sign out, a real button in a form to /ui/logout, not marked as current", rows[-1]["text"] == "Sign out" and rows[-1]["tag"] == "BUTTON" and rows[-1]["href"].endswith("/ui/logout") and not rows[-1]["cur"] and rows[-1]["mark"] is None, rows[-1])
                check(f"{tag}: the menu has no heading row", len(rows) == 2 and s["headings"] == 0, (len(rows), s["headings"]))
                check(f"{tag}: every row is one line, the check on the name's line", all(x["oneLine"] for x in rows) and rows[0]["markOnLine"] is True, rows)
                check(f"{tag}: every row is at least 44 px tall", all(x["h"] >= 43.5 for x in rows), [x["h"] for x in rows])
                check(f"{tag}: the menu lies whole inside the screen, the page does not scroll sideways", s["left"] >= -0.5 and s["right"] <= s["vw"] + 0.5 and s["sw"] <= s["vw"] + 0.5, (s["left"], s["right"], s["vw"], s["sw"]))
                if name == "long": check(f"{tag}: a long name is cut (an ellipsis), not wrapped", rows[0]["clipped"] and rows[0]["oneLine"], rows[0])
                check(f"{tag}: every row has one font family, size and weight, and the current row is not bold", len({(x["family"], x["size"], x["weight"]) for x in rows}) == 1 and rows[0]["weight"] == "400", [(x["family"], x["size"], x["weight"]) for x in rows])
                check(f"{tag}: the current row alone has the check, and no word 'current' on screen", s["marks"] == 1 and rows[0]["mark"] == "✓" and "current" not in s["words"], (s["marks"], s["words"]))
                check(f"{tag}: the current row's label says it is the current board", rows[0]["cur"] and (rows[0]["label"] or "").endswith(", current board"), rows[0]["label"])
                check(f"{tag}: no row is underlined at rest", all(x["deco"] == "none" for x in rows), [x["deco"] for x in rows])
                check(f"{tag}: the words contrast with the menu's ground", all(x["contrast"] >= 4.5 for x in rows), [x["contrast"] for x in rows])
                grounds.setdefault(scheme, set()).add(s["ground"])
                rest = pg.evaluate(ROW, 0)
                box = pg.evaluate("() => { const r = document.querySelector('.bmenu a').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
                pg.mouse.move(box[0], box[1]); pg.wait_for_timeout(60); hov = pg.evaluate(ROW, 0)
                check(f"{tag}: hover is a background color and no underline", hov["deco"] == "none" and hov["bg"] != rest["bg"], (rest, hov))
                pg.mouse.move(1, 1)
                pg.focus("summary.bsw-b"); pg.keyboard.press("Tab"); pg.wait_for_timeout(60); foc = pg.evaluate("() => { const a = document.activeElement; return {first: a === document.querySelectorAll('.bmenu a')[0], deco: getComputedStyle(a).textDecorationLine, bg: getComputedStyle(a).backgroundColor}; }")
                check(f"{tag}: Tab reaches the first row; focus is a background color and no underline", foc["first"] and foc["deco"] == "none" and foc["bg"] != rest["bg"], (rest, foc))
                if SHOTS:
                    os.makedirs(SHOTS, exist_ok=True); pg.screenshot(path=os.path.join(SHOTS, f"menu-{name}-{width}-{scheme}.png"))
                pg.keyboard.press("Escape"); pg.wait_for_timeout(60)
                check(f"{tag}: Escape closes the menu", not pg.evaluate("() => document.querySelector('details.bsw').open"))
                check(f"{tag}: no script error", not errs, errs)
                ctx.close()
    br.close()
check("the menu's ground differs between light and dark", grounds.get("light") and grounds.get("dark") and not grounds["light"] & grounds["dark"], grounds)
print(("ok" if not fails else "FAILED") + f": board menu check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
