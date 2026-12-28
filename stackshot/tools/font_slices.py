"""Build the code font's slices into fonts/: a page downloads only the pieces holding characters it shows.

    uv run --locked --extra fonts python -m stackshot.tools.font_slices

It downloads Naver's D2Coding release (pinned by SHA-256, read in memory), subsets the regular TTF into WOFF2 files and writes
fonts/slices.json, the @font-face order and unicode-range of each (stackshot/web/render.py reads it). The font is under the SIL
Open Font License 1.1 with the Reserved Font Name "D2Coding", and a subset is a Modified Version, so the slices are named
"Stackshot Mono"; their copyright and license name records stay, and fonts/OFL.txt ships beside them. It then checks its own
output: every character of the source is in a slice, with the source's outline, hinting program and advance width.
"""
import hashlib
import io
import json
import sys
import urllib.request
import zipfile

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

from stackshot import paths as _paths

URL = "https://github.com/naver/d2-coding-font/releases/download/VER1.4.0/D2Coding-Ver1.4.0-20261003.zip"
SHA256 = "17e2da5e2879006eb725b87943f7988736ef8b6c9f8b84bc8e3bdbcb8dd46744"
MEMBER = "D2Coding/D2Coding-Ver1.4.0-20261003.ttf"
FAMILY = "Stackshot Mono"
STEM = "StackshotMono"

SYLLABLES = range(0xAC00, 0xD7A4)
JAMO = range(0x3130, 0x3190)
RARE_SLICES = 8

# name -> the unicode-range it declares; disjoint. Hangul is added below.
BLOCKS = {
    "latin": [(0x0000, 0x00FF), (0x0300, 0x036F), (0x2000, 0x206F), (0x2190, 0x22FF), (0x2500, 0x25FF)],
    "symbols": [(0x0100, 0x02FF), (0x0370, 0x1FFF), (0x2070, 0x218F), (0x2300, 0x24FF), (0x2600, 0x2E7F), (0xA000, 0xABFF), (0xFB00, 0xFE2F)],
    "cjk": [(0x2E80, 0x312F), (0x3190, 0x33FF), (0xFE30, 0xFFEF)],      # kana, CJK punctuation, the full-width forms
    "hanja-1": [(0x3400, 0x66FF)],
    "hanja-2": [(0x6700, 0x7FFF)],
    "hanja-3": [(0x8000, 0x9FFF), (0xF900, 0xFAFF)],
    "private": [(0xE000, 0xF8FF)],
}


def common_syllables():
    """The 2350 syllables of KS X 1001, the everyday set: the ones the euc-kr codec writes in two bytes (it spells the rest jamo by jamo)."""
    return {c for c in SYLLABLES if len(chr(c).encode("euc-kr")) == 2}


def plan(codepoints):
    """[(name, declared ranges, code points)] in @font-face order. A browser tries the LAST declared face first, so the common Hangul
    slice comes after the rare ones and declares the whole syllable block: text of common syllables fetches it alone, and a rare
    syllable falls through to the one rare slice whose range holds it."""
    common = common_syllables()
    out = [(name, ranges, {c for c in codepoints if any(a <= c <= b for a, b in ranges)}) for name, ranges in BLOCKS.items()]
    step = -(-len(SYLLABLES) // RARE_SLICES)
    for i in range(RARE_SLICES):
        chunk = SYLLABLES[i * step:(i + 1) * step]
        out.append((f"hangul-rare-{i + 1}", [(chunk[0], chunk[-1])], {c for c in chunk if c in codepoints and c not in common}))
    jamo = (JAMO[0], JAMO[-1])
    out.append(("hangul", [jamo, (SYLLABLES[0], SYLLABLES[-1])], {c for c in codepoints if c in common or c in JAMO}))
    return out


def rename(font):
    names = font["name"]
    names.names = [r for r in names.names if r.nameID != 20]
    for r in names.names:
        if r.nameID in (1, 3, 4, 6, 16, 18, 21, 22):
            r.string = str(r).replace("D2Coding", STEM if r.nameID == 6 else FAMILY)


def subset(source, codepoints):
    font = TTFont(io.BytesIO(source), recalcTimestamp=False)
    options = Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.name_legacy = True
    options.notdef_outline = True
    sub = Subsetter(options)
    sub.populate(unicodes=codepoints)
    sub.subset(font)
    rename(font)
    font.flavor = "woff2"
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def drawn(font, glyphs, codepoint):
    """What shows for a character: its flattened outline, its hinting bytecode and its advance."""
    name = font.getBestCmap()[codepoint]
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    program = getattr(font["glyf"][name], "program", None)
    return pen.value, program.getBytecode() if program else b"", font["hmtx"][name]


def main(argv: list[str] | None = None) -> int:
    with urllib.request.urlopen(URL, timeout=120) as r:
        archive = r.read()
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise SystemExit("font_slices: the downloaded archive is not the pinned one")
    source = zipfile.ZipFile(io.BytesIO(archive)).read(MEMBER)
    full = TTFont(io.BytesIO(source))
    full_glyphs = full.getGlyphSet()
    codepoints = set(full.getBestCmap())
    out = _paths.ROOT / "fonts"
    for old in out.glob(f"{STEM}-*.woff2"):
        old.unlink()
    manifest, covered = [], set()
    for name, ranges, wanted in plan(codepoints):
        data = subset(source, wanted)
        file = f"{STEM}-{name}.woff2"
        (out / file).write_bytes(data)
        manifest.append({"file": file, "unicodeRange": ",".join(f"U+{a:04X}-{b:04X}" for a, b in ranges)})
        font = TTFont(io.BytesIO(data))
        glyphs = font.getGlyphSet()
        # the subsetter also keeps the mirror image of a bracket or angle it keeps, so a slice can hold a few characters more
        got = set(font.getBestCmap())
        if not wanted <= got <= codepoints:
            raise SystemExit(f"font_slices: {file} does not hold the characters it should")
        for c in got:
            if drawn(font, glyphs, c) != drawn(full, full_glyphs, c):
                raise SystemExit(f"font_slices: U+{c:04X} in {file} is not drawn as in the source")
        covered |= wanted
        print(f"{file}: {len(wanted)} characters, {len(data)} bytes")
    if covered != codepoints:
        raise SystemExit(f"font_slices: {len(codepoints - covered)} characters of the source are in no slice")
    (out / "slices.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
