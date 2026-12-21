"""The board pages' width caps, read from the stylesheets (a browser check of the rendered widths is in tests/canvas_check.py).

A PC window (1152 CSS px is a 1440 px screen at 125% zoom) must not meet a narrow cap: the content column (`main`, which holds the header too) is at least 1200 px, and the item brief
page's item box has no cap of its own that would leave it narrower than the header. The sign-in, join and audits-notes reading widths stay.

    tests/run-suite wide_pages  -> exit 0 / 1"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stackshot.web.ui import brief_assets
from stackshot.web.ui.render import Board

fails = []
def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"), flush=True)
    if not cond: fails.append(name)

css = Board._css(None)
caps = re.findall(r"(?:^|[};\n])main\{max-width:(\d+)px", css)
check("the content column has one max-width, at least 1200 px", len(caps) == 1 and int(caps[0]) >= 1200, caps)
check("the item brief page's item box and its changed-notice have no max-width of their own",
      not re.search(r"#brief-page>\.(bitem|bchanged)\{[^}]*max-width", brief_assets.CSS), re.findall(r"#brief-page>\.b(?:item|changed)\{[^}]*\}", brief_assets.CSS))
check("the canvas frame takes the width of its column", ".bcanvas>iframe{flex:none;width:100%" in brief_assets.CSS and ".imain .bcanvas>iframe{width:100%" in css)

print(("ok" if not fails else "FAILED") + f": wide pages, {len(fails)} failed"); sys.exit(1 if fails else 0)
