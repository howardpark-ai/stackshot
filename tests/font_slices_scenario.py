"""The code font is served in unicode-range slices (stackshot/tools/font_slices.py, fonts/). Held here: the slices together hold every
character the full font held (tests/font_coverage.txt), each character is declared by the @font-face of a slice that holds it, ordinary
Korean and English text reaches only the small slices, and no slice uses the font's Reserved Font Name. No network, no live store.

    tests/run-suite font_slices        → exit 0 / 1"""
import json, os, pathlib, sys

from fontTools.ttLib import TTFont

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))

FONTS = pathlib.Path(STACK, "fonts")
full = set()
for line in pathlib.Path(SCR, "font_coverage.txt").read_text(encoding="utf-8").splitlines():
    if line and not line.startswith("#"):
        a, _, b = line.partition("-")
        full.update(range(int(a, 16), int(b or a, 16) + 1))

manifest = FONTS / "slices.json"
slices = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else []
check("fonts/slices.json lists the slices", bool(slices), manifest)
faces = []          # (file, declared code points, code points in the file), in @font-face order
for s in slices:
    font = TTFont(FONTS / s["file"])
    declared = set()
    for part in s["unicodeRange"].split(","):
        a, _, b = part.removeprefix("U+").partition("-")
        declared.update(range(int(a, 16), int(b or a, 16) + 1))
    faces.append((s["file"], declared, set(font.getBestCmap())))
    names = {str(r) for r in font["name"].names if r.nameID in (1, 3, 4, 6, 16, 18, 20, 21, 22)}
    check(f"{s['file']}: no name of the font uses the Reserved Font Name, and the copyright and licence stay",
          names and not any("d2coding" in n.lower() for n in names) and font["name"].getDebugName(0).startswith("Copyright") and "Open Font License" in font["name"].getDebugName(13), names)

check("the files in fonts/ are the listed ones", sorted(p.name for p in FONTS.glob("*.woff2")) == sorted(f for f, _, _ in faces), sorted(p.name for p in FONTS.glob("*.woff2")))
held = set().union(*(h for _, _, h in faces)) if faces else set()
check("the slices together hold exactly the characters of the full font", held == full, (len(full - held), len(held - full), sorted(map(hex, full ^ held))[:10]))
reach = set().union(*(d & h for _, d, h in faces)) if faces else set()
check("every character is in the declared unicode-range of a slice that holds it", full <= reach, sorted(map(hex, full - reach))[:10])

def fetched(text):
    """The files a browser downloads for `text`: per character, the faces whose range holds it, last declared first, until one has it."""
    out = set()
    for c in {ord(x) for x in text}:
        for file, declared, has in reversed(faces):
            if c in declared:
                out.add(file)
                if c in has: break
    return out

english = "git status --short  # nothing to commit, 100% clean"
korean = english + " " + "".join(map(chr, (0xD55C, 0xAE00, 0xC740, 0x20, 0xC774, 0xB807, 0xAC8C, 0x20, 0x314B, 0x314B)))
check("English text downloads the Latin slice alone", fetched(english) == {"StackshotMono-latin.woff2"}, fetched(english))
check("Korean text downloads the Latin and the common Hangul slices alone", fetched(korean) == {"StackshotMono-latin.woff2", "StackshotMono-hangul.woff2"}, fetched(korean))
rare = fetched(chr(0xBDC1))       # a syllable outside KS X 1001
check("a rare syllable adds one rare slice to the common one", len(rare) == 2 and "StackshotMono-hangul.woff2" in rare and any("hangul-rare" in f for f in rare), rare)

sys.path.insert(0, STACK)
from stackshot.web.ui.render_parts import _D2_FACE
from stackshot.web.render import font_href
check("the pages declare one face a slice, in the manifest's order, each with its versioned URL and its range",
      [b.split("}")[0] for b in _D2_FACE.split("@font-face{")[1:]] ==
      [f'font-family:"Stackshot Mono";src:url("{font_href(s["file"])}") format("woff2");font-weight:400;font-style:normal;font-display:swap;unicode-range:{s["unicodeRange"]}' for s in slices]
      and all("?v=" in font_href(s["file"]) for s in slices), _D2_FACE[:300])

print(f"font_slices: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails or not ran else 0)
