"""Scenario test for the item panel's draggable width (ui/brief_assets.py: the handle, its style, the head script that reads the kept width, the panel script that moves it), on the home
page drawn for a board of ONE member and for a board of TWO. Fixture data, a temp folder, no live store, no network. The drag itself in a browser is tests/brief_check.py (the `panelresize` part).

Covers, in each board's page: the handle is one focusable role=separator with aria-orientation, aria-valuemin / max / now and a name, first in the panel; the head script (before the style, so the
panel is not drawn at its old width first) holds the one key, the bounds (320 px, 900 px, 70% of the window, 360 px left to the board) and ignores a stored value that is no whole number in range;
the panel script drags with pointer capture, writes the key only on a drag's end or a key, resets on a double click and Enter, steps 16 px (64 with Shift) and re-clamps on a window resize; the style
hides the handle below the panel's own breakpoint and turns off selection and iframe pointer events during a drag; the default width is the one constant the style uses. With node, the head script
is run against a stand-in window and storage: bad values are ignored, a value is cut to the window. Each of three mutants (no clamp, no kept width, no phone hide) fails a pin.

    tests/run-suite panel_resize  -> exit 0 / 1"""
import os, re, shutil, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)


def pins(page: str, head_js: str, node: bool) -> list[str]:
    """The names of the pins `page` (a home page's html) does not meet."""
    bad = []
    def pin(name, cond):
        if not cond: bad.append(name)
    m = re.search(r'<div id="brief-resize"([^>]*)></div>', page)
    attrs = dict(re.findall(r'([a-z-]+)="([^"]*)"', m.group(1))) if m else {}
    pin("one handle", len(re.findall(r'id="brief-resize"', page)) == 1)
    pin("handle is a vertical separator that can take focus", attrs.get("role") == "separator" and attrs.get("aria-orientation") == "vertical" and attrs.get("tabindex") == "0")
    pin("handle has min, max, now and a name", all(attrs.get(k) for k in ("aria-valuemin", "aria-valuemax", "aria-valuenow", "aria-label")) and attrs.get("aria-valuemin") == "320"
        and attrs.get("aria-valuemax") == "900" and attrs.get("aria-valuenow") == "560")
    pin("handle is the panel's first child", '<aside id="brief" role="dialog" aria-labelledby="brief-title" tabindex="-1" hidden><div id="brief-resize"' in page)
    # the head script: before the style, one key, the bounds
    hs = [s for s in re.findall(r"<script>(.*?)</script>", page, re.S) if "window.ssBW=" in s]
    pin("one head script", len(hs) == 1)
    h = hs[0] if hs else ""
    pin("the head script runs before the style", 0 <= page.find("window.ssBW=") < page.find("#brief{position:fixed"))
    pin("the one key", "key:'ss-brief-width'" in h and page.count("ss-brief-width") == 1)      # the panel script uses W.key, never a second literal
    pin("the bounds", "min:320" in h and "top:900" in h and "def:560" in h and "v*.7" in h and "v-360" in h)
    pin("the clamp", "Math.min(W.max(),Math.max(W.min,n))" in h and "'--bw',W.clamp(n)" in h)
    pin("a stored value is read as digits in range, else ignored", "localStorage.getItem(W.key)" in h and "/^[0-9]{1,4}$/" in h and "n>=W.min&&n<=W.top?n:null" in h)
    pin("applied before the first paint", h.rstrip().endswith("W.apply(W.read())})();") and "<noscript>" not in h)
    # the panel script
    ps = "".join(s for s in re.findall(r"<script>(.*?)</script>", page, re.S) if "window.ssBrief={" in s)
    pin("drags with pointer capture", "H.setPointerCapture(e.pointerId)" in ps and "H.releasePointerCapture(id)" in ps and "'pointerdown'" in ps and "'pointermove'" in ps
        and "'pointerup'" in ps and "'pointercancel'" in ps)
    pin("touch and pen drag, a mouse only with its main button", "e.pointerType==='mouse'&&e.button!==0" in ps)
    pin("selection and iframes are held during a drag and given back", "classList.add('brief-resizing')" in ps and "classList.remove('brief-resizing')" in ps
        and "body.brief-resizing{user-select:none;-webkit-user-select:none" in page and "body.brief-resizing iframe{pointer-events:none}" in page)
    pin("the width is kept when a drag ends or a key moves it, not while it moves", "localStorage.setItem(W.key,String(n))" in ps and "widen(sw+(sx-e.clientX),false)" in ps
        and "widen(wide(),true)" in ps and "widen(wide()+d*(e.shiftKey?64:16),true)" in ps)
    pin("a drag moves the width by the pointer's distance from where it began, and the window's room is its clientWidth, not innerWidth (a scrollbar is not the panel's)", "sx=e.clientX;sw=wide()" in ps and "innerWidth" not in ps and "innerWidth" not in h and "var v=document.documentElement.clientWidth;" in h)
    pin("arrows step 16 px, Shift 64 px, left widens", "e.key==='ArrowLeft'?1:e.key==='ArrowRight'?-1:0" in ps)
    pin("a double click and Enter go back to the default and forget the kept width", "addEventListener('dblclick',fresh)" in ps and "e.key==='Enter'" in ps
        and "localStorage.removeItem(W.key)" in ps and "W.apply(null)" in ps)
    pin("a window resize clamps the kept width again", "addEventListener('resize',function(){if(rz)return;rz=requestAnimationFrame(function(){rz=0;W.apply(W.read());grip()})})" in ps)
    pin("the handle's numbers follow the panel when it opens", "lay();mark();grip();" in ps)
    # the style
    pin("handle: col-resize, 8 px, shown on hover and focus, colors from the page", "#brief-resize{position:absolute;" in page and "cursor:col-resize" in page and "width:8px" in page
        and "#brief-resize:hover::after,#brief-resize:focus-visible::after" in page and "background:var(--acc)" in page)
    pin("hidden (not inert) below the panel's breakpoint", "@media(max-width:799.98px){#brief-resize{display:none}" in page)
    pin("the default width is the constant", ":root{--bw-def:min(560px,48vw)}" in page and "var(--bw,var(--bw-def))" in page)
    if node:
        pin("head script: bad values ignored, good values cut to the window", node_run(h) == "ok")
    return bad


NODE_TEST = r"""
const store={};let width=1280;
global.localStorage={getItem:k=>(k in store?store[k]:null),setItem:(k,v)=>{store[k]=String(v)},removeItem:k=>{delete store[k]}};
const props={};
global.document={documentElement:{clientWidth:1280,style:{setProperty:(k,v)=>{props[k]=v},removeProperty:k=>{delete props[k]}}}};
global.window=global;
function run(w,val){width=w;document.documentElement.clientWidth=w;window.innerWidth=w+15;for(const k in props)delete props[k];if(val===undefined)delete store['ss-brief-width'];else store['ss-brief-width']=val;
 eval(process.argv[1]);return props['--bw']}
const bad=[];function eq(n,a,b){if(a!==b)bad.push(n+': '+a+' != '+b)}
eq('none',run(1280),undefined);
eq('in range',run(1280,'700'),'700px');
eq('cut to 70% and the 360 px left',run(1280,'900'),'896px');
eq('cut to the board column',run(900,'800'),'540px');
eq('narrow window floor',run(800,'900'),'440px');
eq('too small ignored',run(1280,'319'),undefined);
eq('too large ignored',run(1280,'901'),undefined);
eq('not a number',run(1280,'abc'),undefined);
eq('a decimal',run(1280,'500.5'),undefined);
eq('empty',run(1280,''),undefined);
eq('negative',run(1280,'-400'),undefined);
eq('exponent',run(1280,'5e2'),undefined);
console.log(bad.length?bad.join('; '):'ok');
"""


def node_run(head_js: str) -> str:
    src = head_js
    p = subprocess.run(["node", "-e", NODE_TEST, src], capture_output=True, text=True, timeout=60)
    return p.stdout.strip() or p.stderr[-300:]


def board(several: bool):
    import _messaging_names as N
    T = N.setup(several, "panelresize-" + ("two-" if several else "one-"))
    from stackshot.core import members as M
    from stackshot.web.ui import render as R
    names = [p.name for p in M.members()]
    fails = []
    def check(name, cond, got=None):
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    check("the members are as set up", names == (["Oliver", "Dana", "Eli"] if several else ["Oliver"]), names)
    page = R.Board(str(T / "store")).html()
    node = shutil.which("node") is not None
    for name in pins(page, "", node): check(name, False)
    # the mutants: each one line of the page's own text taken out, and the pins must notice
    hs = [s for s in re.findall(r"<script>(.*?)</script>", page, re.S) if "window.ssBW=" in s][0]
    MUT = (("no clamp", "clamp:function(n){return Math.min(W.max(),Math.max(W.min,n))}", "clamp:function(n){return n}", "the clamp"),
           ("no kept width (write)", "localStorage.setItem(W.key,String(n))", "0", "the width is kept when a drag ends or a key moves it, not while it moves"),
           ("no kept width (read)", "var s=localStorage.getItem(W.key);", "var s=null;", "a stored value is read as digits in range, else ignored"),
           ("no phone hide", "@media(max-width:799.98px){#brief-resize{display:none}", "@media(max-width:799.98px){", "hidden (not inert) below the panel's breakpoint"),
           ("no range check", "n>=W.min&&n<=W.top?n:null", "n", "a stored value is read as digits in range, else ignored"))
    for what, old, new, expect in MUT:
        check(f"the mutant '{what}' is in the page to be taken out", old in page, old)
        got = pins(page.replace(old, new), "", node)
        check(f"the mutant '{what}' fails a pin", expect in got, got)
    if node:
        got = pins(page.replace("clamp:function(n){return Math.min(W.max(),Math.max(W.min,n))}", "clamp:function(n){return n}").replace("Math.min(W.max(),Math.max(W.min,n))", "n"), "", node)
        check("without the clamp the head script's own run fails", "head script: bad values ignored, good values cut to the window" in got, got)
        got = pins(page.replace("n>=W.min&&n<=W.top?n:null", "n"), "", node)
        check("without the range check the head script's own run fails", "head script: bad values ignored, good values cut to the window" in got, got)
    if shutil.which("node"):
        f = T / "head.js"; f.write_text(hs, encoding="utf-8")
        p = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
        check("the head script is valid JavaScript", p.returncode == 0, p.stderr[:400])
        ps = "".join(s for s in re.findall(r"<script>(.*?)</script>", page, re.S) if "window.ssBrief={" in s)
        f = T / "panel.js"; f.write_text(ps, encoding="utf-8")
        p = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
        check("the panel script is valid JavaScript", p.returncode == 0, p.stderr[:400])
    print(("FAILED" if fails else "ok") + f": panel_resize on a board of {'two or more' if several else 'one'} member{'s' if several else ''}" + (f", failed: {len(fails)}" if fails else ""))
    sys.stdout.flush()
    os._exit(1 if fails else 0)      # as the other suites end: nothing a thread left behind holds the process


if __name__ == "__main__":
    if sys.argv[1:2] == ["--board"]:
        board(sys.argv[2] == "two")
    code = 0
    for b in ("one", "two"):
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--board", b], capture_output=True, text=True, timeout=900)
        sys.stdout.write(r.stdout); sys.stderr.write(r.stderr)
        if r.returncode != 0: code = 1
    print("ok: panel_resize scenario" if not code else "FAILED: panel_resize scenario"); sys.exit(code)
