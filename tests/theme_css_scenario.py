"""Scenario test for stackshot/core/theme.css, the one stylesheet that holds the board's colors (read by stackshot/core/theme.py).

Covers:
  * the page's stylesheet (Board._css) carries theme.css's text, once, and defines no theme token a second time;
  * every ui/render*.py module (all the render modules, found by glob at run time), the files render_css.py, render_brief.py and render_js.py load from ui/static/, service/canvas_page.py and shared/colortool.js hold no color literal (hex, an rgb or hsl function, a named color in a color property) outside theme.css, but the ones on a short allow list,
    each with its reason; an allow entry that no longer matches a literal fails too (the list cannot go stale);
  * theme.value() reads a token, and the canvas page (service/canvas_page.py) is served with the same values it was served with before the colors moved;
  * shared/colortool.js, a verbatim shared source that another app pins and that cannot read a page's variables, keeps its dark neutrals as constants: they must equal theme.css's dark tokens.

    tests/run-suite theme_css        → exit 0 / 1"""
import logging, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, SCR)
import _colors as C
import _scratch
from stackshot.core import theme

ran, fails = [], []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok:
        fails.append(name); print(f"FAIL {name}: {detail}")

THEME_FILE = pathlib.Path(STACK, "stackshot/core/theme.css")
text = THEME_FILE.read_text(encoding="utf-8")

# ---- 1. the page's stylesheet inlines theme.css
logging.disable(logging.INFO)
tmp = _scratch.mkdtemp(prefix="themecss-"); (pathlib.Path(tmp) / "store").mkdir()
from stackshot.web.ui import render
css = render.Board(f"{tmp}/store")._css()
check("theme.py holds theme.css's text (outer newlines trimmed)", theme.CSS == text.strip("\n") and len(theme.CSS) > 2000, len(theme.CSS))
check("the page's stylesheet carries theme.css's content, once", css.count(theme.CSS) == 1, css.count(theme.CSS))
check("no placeholder of the template is left in the stylesheet", "__THEME__" not in css)
defs = [m.group(1) for m in re.finditer(r"(?<![\w-])(--[\w-]+):[^;}]*[;}]", theme.CSS)]
twice = sorted({d for d in defs if d in ("--bg", "--fg", "--card", "--orange", "--ibd", "--lab-bg", "--shadow-top", "--scrim")
                and len(re.findall(re.escape(d) + r":", css)) != len(re.findall(re.escape(d) + r":", theme.CSS))})
check("the page's own rules define none of the theme's tokens again (the tokens are in theme.css only)", not twice, twice)
tok = C.resolved(css)
check("both palettes resolve from the inlined file (light page #fafaf8, dark page #161617)", tok["light"].get("--bg") == "#fafaf8" and tok["dark"].get("--bg") == "#161617", (tok["light"].get("--bg"), tok["dark"].get("--bg")))
check("theme.value reads a token and raises on one that is not there", theme.value("canvas-link") == "#2f72de" and theme.value("shadow-top") == "rgba(0,0,0,.45)", None)
try: theme.value("no-such-token"); gone = False
except KeyError: gone = True
check("theme.value raises KeyError for a missing token", gone)

# ---- 2. no color literal outside theme.css
# literal (lower case) -> why it may stay. Only the shared color tool has any: it is a verbatim copy another app pins, with its own version line, and it computes with hex strings in JS.
ALLOW = {
    "shared/colortool.js": {
        "#161617": "DK, the near-black label and the dark page: equals theme.css's dark --bg (checked below)",
        "#ffffff": "WH, the white label, and the white of each preset: equals theme.css's light --on-acc (checked below)",
        "#1f1f21": "NEUTRAL.card: equals theme.css's dark --card (checked below)",
        "#2c2c2e": "NEUTRAL.line: equals theme.css's dark --line (checked below)",
        "#ececea": "NEUTRAL.fg: equals theme.css's dark --fg (checked below)",
        "#a3a29d": "NEUTRAL.mut and NEUTRAL.disfg: equal theme.css's dark --mut and --dis-fg (checked below)",
        "#929190": "NEUTRAL.ibd: equals theme.css's dark --ibd (checked below)",
        "#2a2a2c": "NEUTRAL.disbg: equals theme.css's dark --dis-bg (checked below)",
        "#7cb7ff": "the Sky preset: a combination the user can pick, data of the tool and not the board's theme",
        "#2a6fd0": "the Sky preset",
        "#14283f": "the Sky preset",
        "#5fd3a6": "the Mint preset",
        "#18805d": "the Mint preset",
        "#10302a": "the Mint preset",
        "#b79cff": "the Violet preset",
        "#7a52e0": "the Violet preset",
        "#251c46": "the Violet preset",
        "#ff8fb0": "the Rose preset",
        "#d6336c": "the Rose preset",
        "#40182a": "the Rose preset",
        "#000000": "the black a free pick falls back to when a field is empty, and the black label under a light fill: a computed value, not a theme color",
        "#4a90d9": "the example hex in the panel's 'six digits' hint, a sample of the format",
        "rgba(0,0,0,.45)": "the panel's own shadow, in the tool's stylesheet that the page injects (the tool runs on pages that have no theme.css)",
    },
    # The render modules were scanned as one file before the split; these literals sat unseen in render_css.py and render_js.py once it moved.
    "stackshot/web/ui/render_css.py": {
        "#ad4608": "named in a comment only, the light value of theme.css's --orange",
        "#f0a06a": "named in a comment only, the dark value of theme.css's --orange",
    },
    "stackshot/web/ui/static/answer-cards.css": {
        "#f1f0ec": "--keybg in the card stylesheet, the key-cap fill of the light page: a token of the cards' own sheet, not defined in theme.css",
        "#2a2a2d": "--keybg of the dark page, the same card-sheet token (set for the OS dark scheme and for data-theme=dark)",
    },
    "stackshot/web/ui/static/panel-order.css": {
        "rgba(0,0,0,.22)": "the shadow of the panel's move menu (.pmenu), a drop shadow that reads the same on both pages",
    },
    "stackshot/web/ui/render_js.py": {
        "#fafaf8": "the light theme-color meta of the page head: equals theme.css's light --bg (a meta tag cannot read a page variable)",
        "#161617": "the dark theme-color meta of the page head: equals theme.css's dark --bg (a meta tag cannot read a page variable)",
    },
}
SHEETS = sorted("stackshot/web/ui/static/" + n for m in ("render_css", "render_brief", "render_js") for n in re.findall(r'asset\("([^"]+)"\)', pathlib.Path(STACK, f"stackshot/web/ui/{m}.py").read_text(encoding="utf-8")))
check("the files render_css.py, render_brief.py and render_js.py load are found, the card sheet, the main sheet and the live script among them",
      {"stackshot/web/ui/static/answer-cards.css", "stackshot/web/ui/static/board.css", "stackshot/web/ui/static/live.js"} <= set(SHEETS), SHEETS)
FILES = sorted(p.relative_to(STACK).as_posix() for p in pathlib.Path(STACK, "stackshot/web/ui").glob("render*.py")) + SHEETS + ["stackshot/service/canvas_page.py", "shared/colortool.js"]
check("the scan list holds the render modules (render.py and render_css.py among them)", {"stackshot/web/ui/render.py", "stackshot/web/ui/render_css.py"} <= set(FILES), FILES)
NAMES = "white|black|red|green|blue|gray|grey|silver|yellow|purple|pink|brown|navy|teal|cyan|magenta|lime|maroon|olive|aqua|fuchsia|gold|indigo|violet"
NAMED = re.compile(r"(?:^|[\s\"'{;(])(?:color|background(?:-color)?|border(?:-[a-z]+)?(?:-color)?|outline(?:-color)?|fill|stroke|box-shadow|text-shadow)\s*:[^;}\"']*?\b(" + NAMES + r")\b", re.I)
for rel in FILES:
    src = pathlib.Path(STACK, rel).read_text(encoding="utf-8")
    found = {lit.lower() for lit, _hsl, _kind in C.literals(src) if not re.match(r"(?:rgb|hsl)a?\([A-Za-z_]", lit)} | {      # rgb(h) in the tool is its own function, a call and not a color
m.group(1).lower() for m in NAMED.finditer(src)}
    allow = ALLOW.get(rel, {})
    check(f"{rel}: no color literal but the allow list's ({len(allow)} entries)", not (found - set(allow)), sorted(found - set(allow)))
    check(f"{rel}: every allow-list entry still matches a literal in the file", not (set(allow) - found), sorted(set(allow) - found))
check("every allow-list entry names its reason", all(isinstance(r, str) and len(r) > 10 for d in ALLOW.values() for r in d.values()))

# the page head's two theme-color metas (the app's title bar) must follow the page background, read from the files
head = pathlib.Path(STACK, "stackshot/web/ui/render_js.py").read_text(encoding="utf-8")
def _meta(scheme):
    m = re.search(r'<meta name="theme-color" content="(#[0-9a-fA-F]{3,8})" media="\(prefers-color-scheme: ' + scheme + r'\)">', head)
    return m.group(1).lower() if m else None
for scheme in ("light", "dark"):
    meta, bg = _meta(scheme), tok[scheme].get("--bg")
    check(f"render_js.py's {scheme} theme-color meta equals theme.css's {scheme} --bg", bool(meta) and bool(bg) and C.full(meta) == C.full(bg), f"meta {meta} vs --bg {bg}")

# ---- 3. the canvas page is served with what it was served with before the colors moved
from stackshot.service import canvas_page as P
check("canvas_page: the link colors are the ones it always had", (P.LINK_COLOR, P.LINK_LIGHT) == ("#2f72de", "#8ab4f8"), (P.LINK_COLOR, P.LINK_LIGHT))
check("canvas_page: a light-only page is drawn on white", P._theme_style("light", light_only=True) == "<style data-canvas-theme>:where(html){color-scheme:light;background-color:#fff}</style>", P._theme_style("light", light_only=True))
check("canvas_page: the tip bubble keeps its dark fill, white text and shadow", "background:#222;color:#fff;font:14px/1.4 system-ui,sans-serif;text-align:left;white-space:pre-wrap;box-shadow:0 2px 10px rgba(0,0,0,.4)}</style>" in P._STYLE_TIP, P._STYLE_TIP[-160:])

# ---- 4. the shared color tool's constants mirror theme.css's dark palette
js = pathlib.Path(STACK, "shared/colortool.js").read_text(encoding="utf-8")
m_dk = re.search(r"var DK = '(#[0-9a-fA-F]{6})', WH = '(#[0-9a-fA-F]{6})'", js)
m_ne = re.search(r"var NEUTRAL = \{([^}]*)\}", js)
neutral = dict(re.findall(r"(\w+): '(#[0-9a-fA-F]{6})'", m_ne.group(1))) if m_ne else {}
dark = {}
for body in re.findall(r"(?:^|\})\s*:root\[data-theme=dark\]\{([^}]*)\}", theme.CSS):
    dark.update(dict(re.findall(r"(--[\w-]+):\s*([^;]+)", body)))
check("colortool.js: DK, WH and NEUTRAL are found", bool(m_dk) and len(neutral) == 8, (m_dk, neutral))
MIRROR = {"bg": "--bg", "card": "--card", "line": "--line", "fg": "--fg", "mut": "--mut", "ibd": "--ibd", "disbg": "--dis-bg", "disfg": "--dis-fg"}
for k, tk in MIRROR.items():
    check(f"colortool.js NEUTRAL.{k} equals theme.css's dark {tk}", neutral.get(k, "").lower() == dark.get(tk, "?").lower(), (neutral.get(k), dark.get(tk)))
check("colortool.js DK equals theme.css's dark --bg", bool(m_dk) and m_dk.group(1).lower() == dark.get("--bg", "?").lower(), (m_dk and m_dk.group(1), dark.get("--bg")))
light_on = re.search(r"(?<![\w-])--on-acc:(#[0-9a-fA-F]{3,6})", theme.CSS)
check("colortool.js WH equals theme.css's light --on-acc (white)", bool(m_dk) and bool(light_on) and C.full(light_on.group(1)) == m_dk.group(2).lower(), (m_dk and m_dk.group(2), light_on and light_on.group(1)))

n_bad = len(fails)
print(f"{len(ran) - n_bad}/{len(ran)} checks passed")
sys.exit(1 if n_bad else 0)
