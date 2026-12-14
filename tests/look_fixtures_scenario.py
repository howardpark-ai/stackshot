"""Scenario test for the fixtures of the browser look checks: they must draw a page the way the live app does. A browser is not needed here.

The explain check opens saved pages from `file://` and the account-pages check serves two pages from a stand-in, so the logo beside the site title (`<img src="/favicon.svg?v=...">`) has no file behind it and the
screenshots showed a broken-image icon that the live app never shows. tests/_look_assets.py is what both fixtures use to give the logo its file: the real icon file (icons/favicon.svg, the one the board's own route serves).
This proves, against the real server, that

  * the pages those fixtures draw name the logo at /favicon.svg, and the real route answers it with the bytes of the file the fixtures use;
  * a page made ready for `file://` has no address left that a file has no answer for, and still shows the logo;
  * the stand-in's answer for the logo is the same bytes and type as the real route's, and any other address it does not know stays "not found".

    tests/run-suite look_fixtures        -> exit 0 / 1"""
import base64, os, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _home_look as HL

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""), flush=True)


LOGO = re.compile(r'<img\b[^>]*\bsrc="(/favicon\.svg(?:\?v=[0-9a-f]+)?)"')

env = HL.start()
try:
    import httpx
    import _look_assets as LA
    client = httpx.Client(base_url=env.base, follow_redirects=False, timeout=20)
    ck = env.cookie(HL.ADA); client.cookies.set(ck["name"], ck["value"])
    pages = {}
    for path in ("/runners", "/audits"):
        r = client.get(path, headers=HL.NAV)
        check(f"{path} answers a page", r.status_code == 200, (r.status_code, r.text[:120]))
        pages[path] = r.text
        m = LOGO.search(r.text)
        check(f"{path}: the site title's logo is an image at /favicon.svg", m is not None, r.text[:300])
        if m is None:
            continue
        real = client.get(m.group(1), headers={"accept": "image/svg+xml,image/*"})
        check(f"{path}: the real route answers the logo's address with the icon file's bytes as SVG", real.status_code == 200 and real.content == LA.FAVICON.read_bytes() and "svg" in real.headers.get("content-type", ""),
              (real.status_code, real.headers.get("content-type")))
        got = LA.asset(m.group(1))
        check(f"{path}: the stand-in answers the same address with the same bytes and type", got is not None and got[1] == real.content and got[0] == real.headers.get("content-type", "").split(";")[0], got and got[0])
        ready = LA.inline_favicon(r.text)
        check(f"{path}: a page made ready for file:// no longer has a logo image at /favicon.svg, and its logo is the icon's own bytes", LOGO.search(ready) is None
              and ("data:image/svg+xml;base64," + base64.b64encode(real.content).decode()) in ready, ready[:200])
    check("an address the stand-in does not know stays unanswered", LA.asset("/nothing-here.svg") is None and LA.asset("/runners") is None)
    check("a page with no logo is left as it was", LA.inline_favicon("<p>x</p>") == "<p>x</p>")
finally:
    env.stop()

if fails:
    print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: look fixtures, {len(ran)} checks")
